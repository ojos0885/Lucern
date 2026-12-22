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
import { createWindowsPortableZip } from './lib/windows-zip.mjs';
import { generateSha256Sums } from './sign-windows.mjs';
import { buildPlanBInstaller } from '../platforms/windows-x64/setup-ui/build-installer.mjs';

async function findFilesRecursive(rootDir, predicate) {
  const matches = [];
  const entries = await readdir(rootDir, { withFileTypes: true });
  for (const entry of entries) {
    const full = path.join(rootDir, entry.name);
    if (entry.isFile() && predicate(entry.name)) {
      matches.push(full);
    }
  }
  for (const entry of entries) {
    if (entry.isDirectory()) {
      matches.push(...await findFilesRecursive(path.join(rootDir, entry.name), predicate));
    }
  }
  return matches;
}

async function findFileRecursive(rootDir, fileName) {
  const lower = fileName.toLowerCase();
  const matches = await findFilesRecursive(rootDir, name => name.toLowerCase() === lower);
  return matches[0] ?? null;
}

// Linux runners use GNU tar, which cannot read ZIP. Use the same Python
// standard library used to build portable ZIPs there. Keep native bsdtar
// on Windows/macOS and respect explicit archive-tool overrides.
function extractSignPathZip(zipPath, target, tarCommand) {
  if (process.platform === 'linux' && tarCommand === systemTar()) {
    execFileSync('python3', ['-I', '-B', '-m', 'zipfile', '-e', zipPath, target], { stdio: 'inherit' });
    return;
  }
  execFileSync(tarCommand, ['-xf', zipPath, '-C', target], { stdio: 'inherit' });
}

async function resolveSignedInnerBinaries(signedInnerDir, tarCommand) {
  let signedLucernExe = await findFileRecursive(signedInnerDir, 'Lucern.exe');
  let signedUninstallerExe = await findFileRecursive(signedInnerDir, 'Uninstall Lucern.exe');
  let extractedDir = null;

  try {
    if (!signedLucernExe || !signedUninstallerExe) {
      // SignPath multi-file requests may deliver a ZIP archive inside output-artifact-directory.
      const zipFiles = await findFilesRecursive(signedInnerDir, name => name.toLowerCase().endsWith('.zip'));
      if (zipFiles.length > 0) {
        extractedDir = await mkdtemp(path.join(os.tmpdir(), 'lucern-signpath-extract-'));
        for (const zipPath of zipFiles) {
          extractSignPathZip(zipPath, extractedDir, tarCommand);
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
  } catch (error) {
    if (extractedDir) await rm(extractedDir, { recursive: true, force: true });
    throw error;
  }
}

async function pickSetupExeInDir(dir) {
  const isSetupExe = name => name.toLowerCase().endsWith('-setup.exe');
  const setupMatches = (await findFilesRecursive(dir, isSetupExe)).sort();
  if (setupMatches.length > 0) return setupMatches[0];
  // Fallback: SignPath single-file signing may rename the output .exe without keeping the '-Setup.exe' suffix.
  const exeMatches = (await findFilesRecursive(
    dir,
    name => name.toLowerCase().endsWith('.exe') && name.toLowerCase() !== 'uninstall lucern.exe',
  )).sort();
  return exeMatches.length === 1 ? exeMatches[0] : null;
}

export async function resolveSignedSetupInstaller(signedDir, tarCommand = systemTar()) {
  let signedSetup = await pickSetupExeInDir(signedDir);
  let extractedDir = null;

  try {
    if (!signedSetup) {
      // SignPath may deliver a ZIP archive inside output-artifact-directory.
      const zipFiles = (await findFilesRecursive(signedDir, name => name.toLowerCase().endsWith('.zip'))).sort();
      if (zipFiles.length > 0) {
        extractedDir = await mkdtemp(path.join(os.tmpdir(), 'lucern-signpath-setup-extract-'));
        for (const zipPath of zipFiles) {
          extractSignPathZip(zipPath, extractedDir, tarCommand);
        }
        signedSetup = await pickSetupExeInDir(extractedDir);
      }
    }

    if (!signedSetup) {
      throw new Error(`Signed *-Setup.exe not found in ${signedDir}`);
    }
    await access(signedSetup);
    return {
      signedSetup,
      cleanup: async () => {
        if (extractedDir) await rm(extractedDir, { recursive: true, force: true });
      },
    };
  } catch (error) {
    if (extractedDir) await rm(extractedDir, { recursive: true, force: true });
    throw error;
  }
}

export async function promoteSignedWindowsInstaller({
  signedDir,
  outDir,
  metaPath = '',
  tarCommand = systemTar(),
} = {}) {
  const resolved = await resolveSignedSetupInstaller(signedDir, tarCommand);
  try {
    let targetName = '';
    if (metaPath) {
      try {
        const meta = JSON.parse(await readFile(metaPath, 'utf8'));
        if (typeof meta?.installer === 'string' && meta.installer.trim()) {
          targetName = path.basename(meta.installer.trim());
        }
      } catch {
        // Fall back to existing outDir *-Setup.exe or signedSetup basename.
      }
    }
    const existingEntries = await readdir(outDir, { withFileTypes: true });
    if (!targetName) {
      const existingSetups = existingEntries
        .filter(e => e.isFile() && e.name.toLowerCase().endsWith('-setup.exe'))
        .map(e => e.name)
        .sort();
      if (existingSetups.length === 1) {
        targetName = existingSetups[0];
      }
    }
    const destSetup = path.join(outDir, targetName || path.basename(resolved.signedSetup));
    await copyFile(resolved.signedSetup, destSetup);
    const outEntries = await readdir(outDir, { withFileTypes: true });
    const files = outEntries
      .filter(e => {
        if (!e.isFile()) return false;
        const lower = e.name.toLowerCase();
        return (
          lower.endsWith('-setup.exe')
          || lower.endsWith('-portable.zip')
          || lower.endsWith('.tar.gz')
          || lower.endsWith('.manifest.json')
          || lower.endsWith('.delta')
          || lower.endsWith('.delta.json')
        );
      })
      .map(e => e.name)
      .sort()
      .map(name => path.join(outDir, name));
    const sha256Sums = await generateSha256Sums(files, path.join(outDir, 'SHA256SUMS.txt'));
    return {
      installer: destSetup,
      sha256Sums,
      files,
    };
  } finally {
    await resolved.cleanup();
  }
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

    // 2. Rebuild standard non-streaming Portable.zip (Lucern/) with signed Lucern.exe + lucern.portable sentinel
    const portableSentinel = path.join(meta.builtDir, 'lucern.portable');
    await rm(meta.portable, { force: true });
    await writeFile(portableSentinel, JSON.stringify({ portable: true, formatVersion: 1 }) + '\n', 'utf8');
    try {
      await createWindowsPortableZip({ sourceDir: meta.builtDir, outZip: meta.portable, topLevelName: 'Lucern' });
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
  let promoteSetup = false;
  let signedDir = '';
  let outDir = path.resolve('out');
  let metaPath = '';
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--promote-setup') promoteSetup = true;
    else if (argv[i] === '--signed-dir' && argv[i + 1]) signedDir = path.resolve(argv[++i]);
    else if (argv[i] === '--out-dir' && argv[i + 1]) outDir = path.resolve(argv[++i]);
    else if (argv[i] === '--meta' && argv[i + 1]) metaPath = path.resolve(argv[++i]);
  }
  if (promoteSetup) {
    const result = await promoteSignedWindowsInstaller({
      signedDir: signedDir || path.resolve('out/signed'),
      outDir,
      metaPath,
    });
    console.log(`[repack-signed-windows] Promoted ${path.basename(result.installer)} and refreshed SHA256SUMS.txt`);
  } else {
    const result = await repackSignedWindowsArtifacts({
      metaPath: metaPath || path.resolve('out/signpath-inner/repack-meta.json'),
      signedInnerDir: signedDir || path.resolve('out/signed-inner'),
    });
    console.log(`[repack-signed-windows] Rebuilt ${path.basename(result.portable)} and ${path.basename(result.installer)}`);
  }
}
