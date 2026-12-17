/**
 * N6 SignPath Phase 2 helper: inject SignPath-signed inner executables
 * (`Lucern.exe` and `Uninstall Lucern.exe`) back into `Portable.zip` and
 * `Setup.exe` before submitting outer `Setup.exe` to SignPath.
 */

import { access, copyFile, readFile, rm, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { systemTar } from '../src/platform.mjs';
import { appRoot } from './lib/target.mjs';
import { generateSha256Sums } from './sign-windows.mjs';
import { buildPlanBInstaller } from '../platforms/windows-x64/setup-ui/build-installer.mjs';

export async function repackSignedWindowsArtifacts({
  metaPath,
  signedInnerDir,
  iconPath = path.join(appRoot, 'assets/icon.ico'),
  markPath = path.join(appRoot, 'assets/mark.png'),
  tarCommand = systemTar(),
  rebuildInstaller = buildPlanBInstaller,
} = {}) {
  const meta = JSON.parse(await readFile(metaPath, 'utf8'));
  const signedLucernExe = path.join(signedInnerDir, 'Lucern.exe');
  const signedUninstallerExe = path.join(signedInnerDir, 'Uninstall Lucern.exe');
  await access(signedLucernExe);
  await access(signedUninstallerExe);

  // 1. Replace inner Lucern.exe in the unpacked build directory
  await copyFile(signedLucernExe, path.join(meta.builtDir, 'Lucern.exe'));

  // 2. Rebuild Portable.zip with signed Lucern.exe + lucern.portable sentinel
  const portableSentinel = path.join(meta.builtDir, 'lucern.portable');
  await rm(meta.portable, { force: true });
  await writeFile(portableSentinel, JSON.stringify({ portable: true, formatVersion: 1 }) + '\n', 'utf8');
  try {
    execFileSync(
      tarCommand,
      ['--format', 'zip', '-cf', meta.portable, '-C', path.dirname(meta.builtDir), path.basename(meta.builtDir)],
      { stdio: 'inherit' },
    );
  } finally {
    await rm(portableSentinel, { force: true });
  }

  // 3. Rebuild Setup.exe embedding both signed Lucern.exe and signed Uninstall Lucern.exe
  await rm(meta.installer, { force: true });
  await rebuildInstaller({
    sourceDir: meta.builtDir,
    outFile: meta.installer,
    iconPath,
    markPath,
    version: meta.version,
    fileVersion: meta.fileVersion,
    signUninstaller: false,
    prebuiltUninstallerPath: signedUninstallerExe,
  });

  // 4. Refresh SHA256SUMS.txt
  const outDir = path.dirname(meta.installer);
  const sha256Sums = await generateSha256Sums(
    [meta.portable, meta.installer, meta.runtimeArchive, meta.runtimeManifest].filter(Boolean),
    path.join(outDir, 'SHA256SUMS.txt'),
  );
  return {
    portable: meta.portable,
    installer: meta.installer,
    sha256Sums,
  };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const argv = process.argv.slice(2);
  let signedInnerDir = path.resolve('out/signed-inner');
  let metaPath = path.resolve('out/signpath-inner/repack-meta.json');
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--signed-dir' && argv[i + 1]) signedInnerDir = path.resolve(argv[++i]);
    else if (argv[i] === '--meta' && argv[i + 1]) metaPath = path.resolve(argv[++i]);
  }
  const result = await repackSignedWindowsArtifacts({ metaPath, signedInnerDir });
  console.log(`[repack-signed-windows] Rebuilt ${path.basename(result.portable)} and ${path.basename(result.installer)}`);
}
