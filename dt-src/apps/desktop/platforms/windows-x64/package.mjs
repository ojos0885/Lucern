import { packager } from '@electron/packager';
import { access, copyFile, cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { verifyReleaseManifest } from '../../scripts/lib/runtime-compatibility.mjs';
import { manifestLayers, sha256 } from '../../src/bundles.mjs';
import { appRoot } from '../../scripts/lib/target.mjs';
import { PACKAGER, stageApp } from '../../scripts/lib/stage.mjs';
import { createWindowsPortableZip } from '../../scripts/lib/windows-zip.mjs';
import { pruneElectronLocales } from '../../scripts/prune-runtime.mjs';
import { generateSha256Sums, signWindowsArtifact } from '../../scripts/sign-windows.mjs';
import { buildPlanBInstaller } from './setup-ui/build-installer.mjs';
import { buildWindowsStoreMsix, findWindowsSdkTool } from './build-msix.mjs';

/** Windows file versions are four numbers; 1.0 becomes 1.0.0.0 and 1.7.1rc2 becomes 1.7.1.0. */
export const fileVersion = version => {
  const parts = (String(version || '').match(/^\d+\.\d+(?:\.\d+)?/)?.[0] ?? '0.0.0').split('.');
  while (parts.length < 4) parts.push('0');
  return parts.slice(0, 4).join('.');
};

// Lucern-Windows-v<version>-Setup.exe and Lucern-Windows-v<version>-Portable.zip
export default async function packageWindows(target) {
  const { stage, version, pkg, out } = await stageApp(target);
  const publicKey = await readFile(path.join(appRoot, 'assets/runtime-public.pem'));
  const seedManifestPath = path.join(target.seed, 'runtime.json');
  const seedBytes = await readFile(seedManifestPath);
  const seedManifest = verifyReleaseManifest(JSON.parse(seedBytes), publicKey, target, version);
  const [built] = await packager({
    ...PACKAGER, dir: stage, out,
    appVersion: version, buildVersion: fileVersion(version), electronVersion: pkg.devDependencies.electron,
    platform: 'win32', arch: target.arch, icon: path.join(appRoot, 'assets/icon.ico'),
    appCopyright: 'Copyright Lucern Project. Licensed under Apache-2.0.',
    win32metadata: {
      CompanyName: 'Lucern Project', ProductName: 'Lucern',
      FileDescription: 'Lucern for Windows', InternalName: 'Lucern',
      OriginalFilename: 'Lucern.exe', 'requested-execution-level': 'asInvoker',
    },
  });

  // Ship pre-expanded resources/runtime/ and resources/seed/runtime.json (no .tar.gz,
  // and do NOT emit learning-edition.json so standard Lucern userRoot is preserved).
  const resourcesDir = path.join(built, 'resources');
  await cp(target.runtime, path.join(resourcesDir, 'runtime'), { recursive: true, verbatimSymlinks: true });
  await mkdir(path.join(resourcesDir, 'seed'), { recursive: true });
  await writeFile(path.join(resourcesDir, 'seed', 'runtime.json'), seedBytes);

  // 1. Prune Electron locales/ (keep zh-CN.pak and en-US.pak only)
  await pruneElectronLocales(built);

  // 2. Copy NOTICE & THIRD_PARTY_NOTICES.md (Electron owns top-level LICENSE)
  for (const name of ['NOTICE', 'THIRD_PARTY_NOTICES.md']) {
    await copyFile(path.join(stage, name), path.join(built, name));
  }

  // 3. Sign Lucern.exe before packaging Portable.zip and Setup.exe
  await signWindowsArtifact(path.join(built, 'Lucern.exe'));

  const stem = `${target.artifact}-v${version}`;
  const portable = path.join(out, `${stem}-Portable.zip`);
  const portableSentinel = path.join(built, 'lucern.portable');
  await rm(portable, { force: true });

  // 4-6. Write lucern.portable -> pack standard non-streaming Portable.zip (Lucern/) -> delete lucern.portable
  await writeFile(portableSentinel, JSON.stringify({ portable: true, formatVersion: 1 }) + '\n', 'utf8');
  try {
    await createWindowsPortableZip({ sourceDir: built, outZip: portable, topLevelName: 'Lucern' });
  } finally {
    await rm(portableSentinel, { force: true });
  }

  // 7-8. Build Setup.exe via Plan B single-process WPF installer -> sign Setup.exe
  const installer = path.join(out, `${stem}-Setup.exe`);
  await rm(installer, { force: true });

  const prepareSignPathInner = process.env.LUCERN_SIGNPATH_PREPARE_INNER === '1';
  const signPathInnerDir = path.join(out, 'signpath-inner');
  const exportUninstallerPath = prepareSignPathInner ? path.join(signPathInnerDir, 'Uninstall Lucern.exe') : null;

  await buildPlanBInstaller({
    sourceDir: built,
    outFile: installer,
    iconPath: path.join(appRoot, 'assets/icon.ico'),
    markPath: path.join(appRoot, 'assets/mark.png'),
    version,
    fileVersion: fileVersion(version),
    signUninstaller: true,
    exportUninstallerPath,
  });
  await signWindowsArtifact(installer);

  // 8b. Build unsigned Microsoft Store MSIX package when Windows SDK makeappx.exe is present.
  // Uploaded unsigned to Microsoft Partner Center so Microsoft Store re-signs it with Store trust.
  let msix = null;
  if (process.env.LUCERN_SKIP_MSIX !== '1' && await findWindowsSdkTool('makeappx.exe')) {
    msix = path.join(out, `${stem}-Store.msix`);
    const msixSeedDir = path.join(target.seed, 'msix');
    const msixManifestPath = path.join(msixSeedDir, 'runtime.json');
    const hasLayeredMsixSeed = await access(msixManifestPath).then(() => true, () => false);
    if (hasLayeredMsixSeed) {
      const msixManifest = verifyReleaseManifest(
        JSON.parse(await readFile(msixManifestPath, 'utf8')),
        publicKey,
        target,
        version,
      );
      for (const layer of manifestLayers(msixManifest)) {
        if (await sha256(path.join(msixSeedDir, layer.archive)) !== layer.sha256) {
          throw new Error(`Published MSIX layer checksum mismatch: ${layer.archive}`);
        }
      }
      await buildWindowsStoreMsix({
        sourceDir: built,
        msixSeedDir,
        outFile: msix,
        iconPath: path.join(appRoot, 'assets/icon.png'),
        version,
        arch: target.arch,
      });
    } else {
      await buildWindowsStoreMsix({
        sourceDir: built,
        seedArchivePath: path.join(target.seed, seedManifest.archive),
        outFile: msix,
        iconPath: path.join(appRoot, 'assets/icon.png'),
        version,
        arch: target.arch,
      });
    }
  }

  // 9. Export signed Plan 2 parallel-runtime bundle + manifest for seamless in-app hot-switch updates
  const runtimeArchive = path.join(out, seedManifest.archive);
  const runtimeManifest = path.join(out, `Lucern-Runtime-v${version}-${target.id}.manifest.json`);
  await copyFile(path.join(target.seed, seedManifest.archive), runtimeArchive);
  await writeFile(runtimeManifest, seedBytes);
  verifyReleaseManifest(JSON.parse(await readFile(runtimeManifest)), publicKey, target, version);
  if (await sha256(runtimeArchive) !== seedManifest.sha256) throw new Error('Published archive changed');

  // N6: When SignPath release signing is active, stage inner executables + metadata for two-stage signing
  if (prepareSignPathInner) {
    await mkdir(signPathInnerDir, { recursive: true });
    await copyFile(path.join(built, 'Lucern.exe'), path.join(signPathInnerDir, 'Lucern.exe'));
    await writeFile(
      path.join(signPathInnerDir, 'repack-meta.json'),
      JSON.stringify({
        version,
        fileVersion: fileVersion(version),
        builtDir: built,
        portable,
        installer,
        runtimeArchive,
        runtimeManifest,
      }, null, 2) + '\n',
      'utf8',
    );
  }

  // 10. Emit SHA256SUMS.txt last (after signing Portable.zip and Setup.exe)
  const sha256Sums = await generateSha256Sums(
    [portable, installer, runtimeArchive, runtimeManifest, ...(msix ? [msix] : [])],
    path.join(out, 'SHA256SUMS.txt'),
  );
  return [built, portable, installer, ...(msix ? [msix] : []), runtimeArchive, runtimeManifest, sha256Sums];
}
