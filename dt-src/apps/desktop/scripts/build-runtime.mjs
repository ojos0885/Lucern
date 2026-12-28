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
  NODE_OPTIONS: process.env.NODE_OPTIONS?.includes('--max-old-space-size')
    ? process.env.NODE_OPTIONS
    : [process.env.NODE_OPTIONS, '--max-old-space-size=4096'].filter(Boolean).join(' '),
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

async function extractPinnedVcRedistCrt() {
  const spec = target.vcRedist;
  if (!WINDOWS || !spec) return null;
  const cacheDir = path.join(target.local, 'vc-redist-crt');
  const expectedEntries = Object.entries(spec.dlls);
  let cachedOk = true;
  for (const [name, expectedSha] of expectedEntries) {
    try {
      if (await sha256(path.join(cacheDir, name)) !== expectedSha) { cachedOk = false; break; }
    } catch {
      cachedOk = false;
      break;
    }
  }
  if (cachedOk) return cacheDir;

  const installerPath = path.join(target.local, spec.file);
  let needDownload = true;
  try {
    if (await sha256(installerPath) === spec.sha256) needDownload = false;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  if (needDownload) {
    console.log(`[build-runtime] Downloading official Microsoft VC++ ${spec.version} Redistributable...`);
    const response = await fetch(spec.url);
    if (!response.ok) throw new Error(`Microsoft VC_redist download failed: ${response.status}`);
    await pipeline(Readable.fromWeb(response.body), createWriteStream(installerPath));
  }
  if (await sha256(installerPath) !== spec.sha256) {
    throw new Error('Microsoft VC_redist checksum mismatch');
  }

  const extractRoot = path.join(target.local, 'vc-redist-extract');
  const expandedDir = path.join(extractRoot, 'expanded');
  await clear(extractRoot);
  await mkdir(expandedDir, { recursive: true });
  await mkdir(cacheDir, { recursive: true });
  const expandExe = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'expand.exe');
  const burnBytes = await readFile(installerPath);
  const magic = Buffer.from([0x4d, 0x53, 0x43, 0x46, 0x00, 0x00, 0x00, 0x00]); // MSCF\0\0\0\0
  let pos = 0;
  let cabIndex = 0;
  while (true) {
    const idx = burnBytes.indexOf(magic, pos);
    if (idx < 0) break;
    const size = burnBytes.readUInt32LE(idx + 8);
    if (size > 1024 && idx + size <= burnBytes.length) {
      const outerCab = path.join(extractRoot, `burn_${cabIndex}.cab`);
      const outerDir = path.join(extractRoot, `burn_${cabIndex}`);
      await writeFile(outerCab, burnBytes.subarray(idx, idx + size));
      await mkdir(outerDir, { recursive: true });
      execFileSync(expandExe, [outerCab, '-F:*', outerDir], { stdio: 'ignore', windowsHide: true });
      for (const entry of await readdir(outerDir, { withFileTypes: true })) {
        if (!entry.isFile()) continue;
        const innerPath = path.join(outerDir, entry.name);
        const head = (await readFile(innerPath)).subarray(0, 4);
        if (head.toString('ascii') === 'MSCF') {
          execFileSync(expandExe, [innerPath, '-F:*', expandedDir], { stdio: 'ignore', windowsHide: true });
        }
      }
      cabIndex += 1;
    }
    pos = idx + 4;
  }

  const expandedFiles = new Map(
    (await readdir(expandedDir, { withFileTypes: true }))
      .filter(e => e.isFile())
      .map(e => [e.name.toLowerCase(), path.join(expandedDir, e.name)]),
  );
  for (const [dllName, expectedSha] of expectedEntries) {
    const src = expandedFiles.get(`${dllName.toLowerCase()}_amd64`) ?? expandedFiles.get(dllName.toLowerCase());
    if (!src) throw new Error(`Missing ${dllName}_amd64 in official Microsoft VC_redist ${spec.version}`);
    const actualSha = await sha256(src);
    if (actualSha !== expectedSha) {
      throw new Error(`Checksum mismatch for extracted ${dllName}: expected ${expectedSha}, got ${actualSha}`);
    }
    await copyFile(src, path.join(cacheDir, dllName));
  }
  await clear(extractRoot);
  console.log(`[build-runtime] Verified & cached ${expectedEntries.length} official Microsoft VC++ ${spec.version} App-Local CRT DLL(s).`);
  return cacheDir;
}

async function copyAppLocalVsRedistCrt(runtimeDir) {
  if (!WINDOWS) return;
  const customDir = (process.env.LUCERN_VS_REDIST_CRT_DIR ?? '').trim();
  const resolved = customDir ? path.resolve(customDir) : await extractPinnedVcRedistCrt();
  if (!resolved) return;
  const pyDir = path.join(runtimeDir, 'python');
  let copied = 0;
  for (const entry of await readdir(resolved, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.toLowerCase().endsWith('.dll')) continue;
    await copyFile(path.join(resolved, entry.name), path.join(pyDir, entry.name));
    copied += 1;
  }
  if (copied === 0) {
    throw new Error(`App-Local CRT directory (${resolved}) contains no .dll files`);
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
  const wheelhouseDir = (process.env.LUCERN_WHEELHOUSE ?? '').trim();
  if (WINDOWS) {
    let overrideWheels = [];
    if (wheelhouseDir) {
      overrideWheels = (await readdir(wheelhouseDir))
        .filter(name => name.endsWith('.whl'))
        .sort()
        .map(name => path.join(wheelhouseDir, name));
    } else if (Array.isArray(target.cleanWheels) && target.cleanWheels.length > 0) {
      const cleanDir = path.join(target.local, 'clean-wheels');
      await mkdir(cleanDir, { recursive: true });
      for (const spec of target.cleanWheels) {
        const dest = path.join(cleanDir, spec.name);
        let ready = false;
        try {
          if (await sha256(dest) === spec.sha256) ready = true;
        } catch (error) {
          if (error.code !== 'ENOENT') throw error;
        }
        if (!ready) {
          console.log(`[build-runtime] Downloading verified clean Windows wheel ${spec.name}...`);
          const response = await fetch(spec.url);
          if (!response.ok) throw new Error(`Clean wheel download failed (${spec.name}): ${response.status}`);
          await pipeline(Readable.fromWeb(response.body), createWriteStream(dest));
        }
        const actual = await sha256(dest);
        if (actual !== spec.sha256) {
          throw new Error(`Clean wheel checksum mismatch for ${spec.name}: expected ${spec.sha256}, got ${actual}`);
        }
        overrideWheels.push(dest);
      }
    }
    if (overrideWheels.length > 0) {
      console.log(`[build-runtime] Installing ${overrideWheels.length} verified clean Windows wheel override(s)...`);
      run('uv', ['pip', 'install', '--break-system-packages', '--python', python, '--no-deps', '--reinstall', ...overrideWheels]);
    }
  }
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
// All desktop channels (Setup.exe, Portable.zip, Store.msix, and in-app hot-update core archives)
// execute Node via Electron's embedded runtime (ELECTRON_RUN_AS_NODE=1); keep target.local/node
// strictly as a build-time toolchain instead of bundling an ~83 MiB duplicate node binary.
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
// v1.2.5: strip static 10-subject atlas packs by default for desktop releases (on-demand download).
const stripAtlasPacks =
  process.argv.includes('--strip-atlas-packs') || !process.argv.includes('--keep-atlas-packs');
await pruneRuntime({
  runtimeDir: runtime,
  compressBanks: process.argv.includes('--compress-banks'),
  stripAtlasPacks,
});
// Validate the files being shipped, including a reused --assemble tree.
run(python, ['-I', '-B', path.join(runtime, 'core/scripts/build_router_index.py'), '--check']);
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
const runtimePython = path.join(runtime, target.layout.python);
const freeze = execFileSync('uv', ['pip', 'freeze', '--python', runtimePython], { encoding: 'utf8' });
await writeFile(path.join(runtime, 'PYTHON_DEPENDENCIES.txt'), freeze);
await writeFile(path.join(runtime, 'BUILD_INFO.json'), JSON.stringify({
  target: target.id, coreCommit: buildCommit,
  python: target.python.version, node: target.node.version, nodeRuntime: 'electron',
  platform: target.platform, arch: target.arch,
  bundleProfile: bundleProfile.name, includedLocalAsr: bundleProfile.includeLocalAsr,
}, null, 2));
run(runtimePython, [path.join(runtime, 'core/scripts/check_licenses.py'),
  '--runtime', runtime, '--target', target.id, ...(isRelease ? ['--release'] : []),
  '--report', path.join(target.local, 'license-report.json'),
  '--sbom-dir', path.join(target.local, 'sbom'), '--source-root', build]);
// --new-key passes through for throwaway builds, such as pull requests without the release key.
run(process.execPath, [path.join(appRoot, 'scripts/seal-runtime.mjs'), '--target', target.id,
  ...process.argv.filter(arg => arg === '--new-key' || arg === '--release')]);
