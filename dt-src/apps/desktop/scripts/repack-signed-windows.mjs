/**
 * N6 SignPath Phase 2 helper: inject SignPath-signed inner executables
 * (`Lucern.exe` and `Uninstall Lucern.exe`) back into `Portable.zip` and
 * `Setup.exe` before submitting outer `Setup.exe` to SignPath.
 */

import { access, copyFile, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { systemTar } from '../src/platform.mjs';
import { appRoot } from './lib/target.mjs';
import { generateSha256Sums } from './sign-windows.mjs';
import { buildPlanBInstaller } from '../platforms/windows-x64/setup-ui/build-installer.mjs';

async function findFileRecursive(rootDir, fileName) {
  const entries = await readdir(rootDir, { withFileTypes: true });
  for (const entry of entries) {
    const full = path.join(rootDir, entry.name);
    if (entry.isFile() && entry.name.toLowerCase() === fileName.toLowerCase()) {
      return full;
    }
  }
  for (const entry of entries) {
    if (entry.isDirectory()) {
      const nested = await findFileRecursive(path.join(rootDir, entry.name), fileName);
      if (nested) return nested;
    }
  }
  return null;
}

async function resolveSignedInnerBinaries(signedInnerDir, tarCommand) {
  let signedLucernExe = await findFileRecursive(signedInnerDir, 'Lucern.exe');
  let signedUninstallerExe = await findFileRecursive(signedInnerDir, 'Uninstall Lucern.exe');
  let extractedDir = null;

  if (!signedLucernExe || !signedUninstallerExe) {
    // SignPath multi-file requests may deliver a ZIP archive inside output-artifact-directory.
    const entries = await readdir(signedInnerDir, { withFileTypes: true });
    const zipEntries = entries.filter(e => e.isFile() && e.name.toLowerCase().endsWith('.zip'));
    if (zipEntries.length > 0) {
      extractedDir = await mkdtemp(path.join(os.tmpdir(), 'lucern-signpath-extract-'));
      for (const z of zipEntries) {
        execFileSync(tarCommand, ['-xf', path.join(signedInnerDir, z.name), '-C', extractedDir], { stdio: 'inherit' });
      }
      signedLucernExe = signedLucernExe || (await findFileRecursive(extractedDir, 'Lucern.exe'));
      signedUninstallerExe = signedUninstallerExe || (await findFileRecursive(extractedDir, 'Uninstall Lucern.exe'));
    }
  }

  if (!signedLucernExe) {
    throw new Error(`Signed Lucern.exe not found in ${signedInnerDir}`);
  }
  if (!signedUninstallerExe) {
    throw new Error(`Signed Uninstall Lucern.exe not found in ${signedInnerDir}`);
  }
  await access(signedLucernExe);
  await access(signedUninstallerExe);
  return {
    signedLucernExe,
    signedUninstallerExe,
    cleanup: async () => {
      if (extractedDir) await rm(extractedDir, { recursive: true, force: true });
    },
  };
}

export async function repackSignedWindowsArtifacts({
  metaPath,
  signedInnerDir,
  iconPath = path.join(appRoot, 'assets/icon.ico'),
  markPath = path.join(appRoot, 'assets/mark.png'),
  tarCommand = systemTar(),
  rebuildInstaller = buildPlanBInstaller,
} = {}) {
  const meta = JSON.parse(await readFile(metaPath, 'utf8'));
  const resolved = await resolveSignedInnerBinaries(signedInnerDir, tarCommand);
  try {
    const { signedLucernExe, signedUninstallerExe } = resolved;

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
  } finally {
    await resolved.cleanup();
  }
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
