import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import { access, copyFile, mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { signWindowsArtifact } from '../../../scripts/sign-windows.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PAYLOAD_MAGIC_ZIP = Buffer.from('LUCSFX01', 'ascii');
const PAYLOAD_MAGIC_LZMA2 = Buffer.from('LUCSFX02', 'ascii');

/** Locate built-in .NET Framework 4.x x64 compiler (present on Windows 10/11 and windows-2025 CI runners). */
export async function findDotNetFrameworkDir() {
  const windir = process.env.WINDIR || process.env.SystemRoot || 'C:\\Windows';
  const candidates = [
    path.join(windir, 'Microsoft.NET', 'Framework64', 'v4.0.30319'),
    path.join(windir, 'Microsoft.NET', 'Framework', 'v4.0.30319'),
  ];
  for (const dir of candidates) {
    try {
      await access(path.join(dir, 'csc.exe'));
      await access(path.join(dir, 'WPF', 'PresentationFramework.dll'));
      return dir;
    } catch {
      /* try next */
    }
  }
  throw new Error('Could not locate .NET Framework 4.x csc.exe and WPF assemblies');
}

/**
 * Compute the 8-byte-aligned end of the PE section table.
 * Authenticode signing appends PKCS#7 certificates after the overlay without moving section offsets,
 * so the runtime SFX reader locates the LUCSFX01 header deterministically before and after signing.
 */
export function computePePayloadOffset(peBuf) {
  if (peBuf.length < 0x40 || peBuf.readUInt16LE(0) !== 0x5a4d) {
    throw new Error('Invalid PE DOS header (missing MZ)');
  }
  const peOffset = peBuf.readUInt32LE(0x3c);
  if (peOffset + 24 > peBuf.length || peBuf.readUInt32LE(peOffset) !== 0x00004550) {
    throw new Error('Invalid PE signature');
  }
  const numSections = peBuf.readUInt16LE(peOffset + 6);
  const optHeaderSize = peBuf.readUInt16LE(peOffset + 20);
  const sectionTableOffset = peOffset + 24 + optHeaderSize;
  let maxEnd = 0;
  for (let i = 0; i < numSections; i++) {
    const off = sectionTableOffset + i * 40;
    const rawSize = peBuf.readUInt32LE(off + 16);
    const rawPtr = peBuf.readUInt32LE(off + 20);
    const end = rawPtr + rawSize;
    if (end > maxEnd) maxEnd = end;
  }
  return (maxEnd + 7) & ~7;
}

function makeAssemblyInfo({ title, description, version, fileVersion }) {
  const esc = s => String(s || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  return [
    'using System.Reflection;',
    `[assembly: AssemblyTitle("${esc(title)}")]`,
    `[assembly: AssemblyDescription("${esc(description)}")]`,
    '[assembly: AssemblyCompany("Lucern Project")]',
    '[assembly: AssemblyProduct("Lucern")]',
    '[assembly: AssemblyCopyright("Copyright Lucern Project. Licensed under Apache-2.0.")]',
    `[assembly: AssemblyVersion("${esc(fileVersion)}")]`,
    `[assembly: AssemblyFileVersion("${esc(fileVersion)}")]`,
    `[assembly: AssemblyInformationalVersion("${esc(version)}")]`,
    // Opt out of .NET Framework legacy MAX_PATH handling so \\?\ long paths work (runtime trees exceed 260 chars).
    '[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.6.2", FrameworkDisplayName = ".NET Framework 4.6.2")]',
    '',
  ].join('\r\n');
}

function compileCSharp(fxDir, args) {
  const csc = path.join(fxDir, 'csc.exe');
  execFileSync(csc, ['/nologo', '/codepage:65001', '/utf8output', '/optimize+', '/debug-', '/platform:x64', ...args], {
    stdio: 'inherit',
  });
}

function createZipPayload(fxDir, tmpDir, sourceDir, extraRootFiles, zipOutPath) {
  // Compile a tiny native .NET 4.x ZIP packer once in tmpDir: handles 15,000+ files cleanly in seconds with UTF-8 paths.
  const packerCs = path.join(tmpDir, 'ZipPacker.cs');
  const packerExe = path.join(tmpDir, 'ZipPacker.exe');
  const code = `
using System;
using System.IO;
using System.IO.Compression;
using System.Text;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.6.2", FrameworkDisplayName = ".NET Framework 4.6.2")]

class ZipPacker {
  static string LongPath(string p) {
    if (p.Length >= 240 && !p.StartsWith(@"\\\\?\\")) return @"\\\\?\\" + p;
    return p;
  }
  static void AddDir(ZipArchive zip, string rootDir, string curDir) {
    foreach (string file in Directory.GetFiles(LongPath(curDir))) {
      string clean = file.StartsWith(@"\\\\?\\") ? file.Substring(4) : file;
      string rel = clean.Substring(rootDir.Length).TrimStart('\\\\', '/').Replace('\\\\', '/');
      ZipArchiveEntry entry = zip.CreateEntry(rel, CompressionLevel.Optimal);
      using (FileStream fs = new FileStream(LongPath(clean), FileMode.Open, FileAccess.Read, FileShare.Read))
      using (Stream es = entry.Open()) {
        fs.CopyTo(es, 65536);
      }
    }
    foreach (string sub in Directory.GetDirectories(LongPath(curDir))) {
      string clean = sub.StartsWith(@"\\\\?\\") ? sub.Substring(4) : sub;
      AddDir(zip, rootDir, clean);
    }
  }
  static int Main(string[] args) {
    AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
    AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
    string srcRoot = Path.GetFullPath(args[0]).TrimEnd('\\\\');
    string outZip = Path.GetFullPath(args[1]);
    using (FileStream fs = new FileStream(outZip, FileMode.Create, FileAccess.Write, FileShare.None))
    using (ZipArchive zip = new ZipArchive(fs, ZipArchiveMode.Create, false, Encoding.UTF8)) {
      AddDir(zip, srcRoot, srcRoot);
      for (int i = 2; i + 1 < args.Length; i += 2) {
        string entryName = args[i].Replace('\\\\', '/');
        string filePath = args[i + 1];
        ZipArchiveEntry entry = zip.CreateEntry(entryName, CompressionLevel.Optimal);
        using (FileStream efs = new FileStream(LongPath(filePath), FileMode.Open, FileAccess.Read, FileShare.Read))
        using (Stream es = entry.Open()) {
          efs.CopyTo(es, 65536);
        }
      }
    }
    return 0;
  }
}
`;
  return writeFile(packerCs, code, 'utf8').then(() => {
    compileCSharp(fxDir, [
      '/target:exe',
      `/r:${path.join(fxDir, 'System.IO.Compression.dll')}`,
      `/r:${path.join(fxDir, 'System.IO.Compression.FileSystem.dll')}`,
      `/out:${packerExe}`,
      packerCs,
    ]);
    const cliArgs = [sourceDir, zipOutPath];
    for (const [entryName, filePath] of extraRootFiles) {
      cliArgs.push(entryName, filePath);
    }
    execFileSync(packerExe, cliArgs, { stdio: 'inherit' });
  });
}

function resolvePythonWithLzma(sourceDir) {
  const candidates = [
    path.join(sourceDir, 'resources', 'runtime', 'python', 'python.exe'),
    process.env.PYTHON,
    'python3',
    'python',
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      // The bundled interpreter lives inside the already zipped payload.
      execFileSync(candidate, ['-B', '-c', 'import lzma'], { stdio: 'ignore', windowsHide: true });
      return candidate;
    } catch {
      /* try next */
    }
  }
  return null;
}

async function createLzma2Payload({
  sourceDir,
  extraRootFiles,
  outPath,
  tmpDir,
  preset = 6,
  dictSize = null,
  blockSize = null,
  workers = null,
}) {
  const pyExe = resolvePythonWithLzma(sourceDir);
  if (!pyExe) {
    throw new Error('Could not locate a Python 3 runtime with stdlib lzma to build LUCSFX02 solid LZMA2 payload');
  }
  const metaPath = path.join(tmpDir, 'lzma2-meta.json');
  const cliArgs = [
    '-B', // Do not add bytecode to Setup that is absent from Portable.
    path.join(__dirname, 'pack-lzma2-payload.py'),
    '--source-dir', sourceDir,
    '--out-file', outPath,
    '--meta-out', metaPath,
    '--preset', String(preset),
  ];
  if (Number.isInteger(dictSize) && dictSize > 0) {
    cliArgs.push('--dict-size', String(dictSize));
  }
  if (Number.isInteger(blockSize) && blockSize > 0) {
    cliArgs.push('--block-size', String(blockSize));
  }
  if (Number.isInteger(workers) && workers > 0) {
    cliArgs.push('--workers', String(workers));
  }
  for (const [entryName, filePath] of extraRootFiles) {
    cliArgs.push('--extra', entryName, filePath);
  }
  execFileSync(pyExe, cliArgs, { stdio: 'inherit', windowsHide: true });
  return JSON.parse(await readFile(metaPath, 'utf8'));
}

async function computeSha256Buffer(filePath) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(filePath)) {
    hash.update(chunk);
  }
  return hash.digest();
}

async function assembleSfx(stubPath, payloadPath, outFile, { format = 'zip', dictSize = 0, uncompressedSize = 0 } = {}) {
  const stubBuf = await readFile(stubPath);
  const payloadOffset = computePePayloadOffset(stubBuf);
  if (stubBuf.length > payloadOffset) {
    throw new Error(`PE stub length (${stubBuf.length}) exceeds aligned section end (${payloadOffset}); cannot place Authenticode-safe overlay.`);
  }
  const payloadStats = await stat(payloadPath);
  const payloadSha = await computeSha256Buffer(payloadPath);

  const padBuf = Buffer.alloc(payloadOffset - stubBuf.length, 0);
  const header = Buffer.alloc(64, 0);
  const magic = format === 'lzma2' ? PAYLOAD_MAGIC_LZMA2 : PAYLOAD_MAGIC_ZIP;
  magic.copy(header, 0);
  header.writeBigUInt64LE(BigInt(payloadStats.size), 8);
  payloadSha.copy(header, 16);
  if (format === 'lzma2') {
    header.writeUInt32LE(dictSize >>> 0, 48);
    header.writeBigUInt64LE(BigInt(uncompressedSize), 52);
  }

  await mkdir(path.dirname(outFile), { recursive: true });
  await new Promise((resolve, reject) => {
    const out = createWriteStream(outFile);
    out.on('error', reject);
    out.on('finish', resolve);
    out.write(stubBuf);
    if (padBuf.length > 0) out.write(padBuf);
    out.write(header);
    const rs = createReadStream(payloadPath);
    rs.on('error', reject);
    rs.pipe(out);
  });
}

/**
 * Build Plan B single-process WPF Windows installer (`Lucern-Windows-v<version>-Setup.exe`)
 * with embedded real-run v1.3.0 screenshots, matching WPF Plan B uninstaller, and PE-aligned SFX overlay.
 */
export async function buildPlanBInstaller({
  sourceDir,
  outFile,
  iconPath,
  markPath,
  version,
  fileVersion,
  signUninstaller = true,
  prebuiltUninstallerPath = null,
  exportUninstallerPath = null,
  keepArtifactsDir = null,
  compression = (process.env.LUCERN_SETUP_COMPRESSION || 'lzma2').toLowerCase(),
  lzma2Preset = Number(process.env.LUCERN_SETUP_LZMA2_PRESET || 6),
  lzma2DictSize = null,
  lzma2BlockSize = null,
  lzma2Workers = null,
}) {
  const fxDir = await findDotNetFrameworkDir();
  const wpfDir = path.join(fxDir, 'WPF');
  const manifestPath = path.join(__dirname, 'app.manifest');
  const assetsDir = path.join(__dirname, 'assets');

  // Verify every top-level entry in sourceDir matches our strict allowlist (same invariant as NSIS payload)
  const dirEntries = await readdir(sourceDir, { withFileTypes: true });
  const topLevelNames = [];
  for (const entry of dirEntries) {
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(entry.name) ||
        !(entry.isFile() || (entry.isDirectory() && ['resources', 'locales'].includes(entry.name)))) {
      throw new Error(`Unexpected installer entry: ${entry.name}`);
    }
    topLevelNames.push(entry.name);
  }

  const tmpDir = keepArtifactsDir
    ? (await mkdir(keepArtifactsDir, { recursive: true }), keepArtifactsDir)
    : await mkdtemp(path.join(os.tmpdir(), 'lucern-planb-'));

  try {
    const wpfRefs = [
      `/r:${path.join(wpfDir, 'PresentationFramework.dll')}`,
      `/r:${path.join(wpfDir, 'PresentationCore.dll')}`,
      `/r:${path.join(wpfDir, 'WindowsBase.dll')}`,
      `/r:${path.join(fxDir, 'System.Xaml.dll')}`,
    ];

    // 1. Compile or reuse Plan B WPF Uninstaller ("Uninstall Lucern.exe")
    const uninstExe = path.join(tmpDir, 'Uninstall Lucern.exe');
    if (prebuiltUninstallerPath) {
      await access(prebuiltUninstallerPath);
      await copyFile(prebuiltUninstallerPath, uninstExe);
    } else {
      const uninstAsm = path.join(tmpDir, 'UninstAssemblyInfo.cs');
      await writeFile(uninstAsm, makeAssemblyInfo({
        title: 'Lucern Uninstaller',
        description: `Uninstall Lucern for Windows v${version}`,
        version,
        fileVersion,
      }), 'utf8');

      compileCSharp(fxDir, [
        '/target:winexe',
        ...wpfRefs,
        `/win32icon:${iconPath}`,
        `/win32manifest:${manifestPath}`,
        `/resource:${markPath},mark.png`,
        `/out:${uninstExe}`,
        path.join(__dirname, 'LucernUninstaller.cs'),
        uninstAsm,
      ]);

      if (signUninstaller) {
        await signWindowsArtifact(uninstExe);
      }
    }

    if (exportUninstallerPath) {
      await mkdir(path.dirname(exportUninstallerPath), { recursive: true });
      await copyFile(uninstExe, exportUninstallerPath);
    }

    // 2. Compile Plan B WPF Setup Stub ("LucernSetupStub.exe") with mark.png + 3 real-run carousel slides
    const setupAsm = path.join(tmpDir, 'SetupAssemblyInfo.cs');
    const stubExe = path.join(tmpDir, 'LucernSetupStub.exe');
    await writeFile(setupAsm, makeAssemblyInfo({
      title: 'Lucern Setup',
      description: `Lucern for Windows v${version} Setup`,
      version,
      fileVersion,
    }), 'utf8');

    const carouselResources = ['carousel_01.jpg', 'carousel_02.jpg', 'carousel_03.jpg'].map(name => {
      const full = path.join(assetsDir, name);
      return `/resource:${full},${name}`;
    });
    for (const name of ['carousel_01.jpg', 'carousel_02.jpg', 'carousel_03.jpg']) {
      await access(path.join(assetsDir, name));
    }

    compileCSharp(fxDir, [
      '/target:winexe',
      ...wpfRefs,
      `/r:${path.join(fxDir, 'System.IO.Compression.dll')}`,
      `/r:${path.join(fxDir, 'System.IO.Compression.FileSystem.dll')}`,
      `/r:${path.join(fxDir, 'System.Drawing.dll')}`,
      `/r:${path.join(fxDir, 'System.Windows.Forms.dll')}`,
      `/win32icon:${iconPath}`,
      `/win32manifest:${manifestPath}`,
      `/resource:${markPath},mark.png`,
      ...carouselResources,
      `/out:${stubExe}`,
      path.join(__dirname, 'LucernSetup.cs'),
      setupAsm,
    ]);

    // 3. Emit exact top-level payload manifest JSON & pack solid LZMA2 (default) or ZIP payload
    const payloadManifestPath = path.join(tmpDir, '.lucern-payload-manifest.json');
    const manifestEntries = [...topLevelNames, 'Uninstall Lucern.exe', '.lucern-payload-manifest.json'];
    await writeFile(payloadManifestPath, JSON.stringify({ version, entries: manifestEntries }, null, 2) + '\n', 'utf8');

    const extraRootFiles = [
      ['Uninstall Lucern.exe', uninstExe],
      ['.lucern-payload-manifest.json', payloadManifestPath],
    ];
    let payloadFile;
    let payloadFormat = 'zip';
    let payloadMeta = null;

    if (compression === 'lzma2') {
      payloadFile = path.join(tmpDir, 'payload.lzma2');
      payloadFormat = 'lzma2';
      payloadMeta = await createLzma2Payload({
        sourceDir,
        extraRootFiles,
        outPath: payloadFile,
        tmpDir,
        preset: Number.isInteger(lzma2Preset) ? lzma2Preset : 6,
        dictSize: lzma2DictSize,
        blockSize: lzma2BlockSize,
        workers: lzma2Workers,
      });
      const rawMib = (payloadMeta.uncompressedSize / 1048576).toFixed(2);
      const cmpMib = (payloadMeta.compressedSize / 1048576).toFixed(2);
      const dictMib = (payloadMeta.dictSize / 1048576).toFixed(2);
      console.log(
        `[build-installer] Solid LZMA2 payload (LUCSFX02): ${rawMib} MiB -> ${cmpMib} MiB ` +
        `(dict=${dictMib} MiB, preset=${payloadMeta.preset}, blocks=${payloadMeta.blocks ?? 1}, workers=${payloadMeta.workers ?? 1}, files=${payloadMeta.fileCount})`,
      );
    } else if (compression === 'zip') {
      payloadFile = path.join(tmpDir, 'payload.zip');
      await createZipPayload(fxDir, tmpDir, sourceDir, extraRootFiles, payloadFile);
    } else {
      throw new Error(`Unsupported Setup.exe compression mode: ${compression}`);
    }

    // 4. Assemble single-process Authenticode-safe PE-aligned Setup.exe
    await assembleSfx(stubExe, payloadFile, outFile, {
      format: payloadFormat,
      dictSize: payloadMeta?.dictSize ?? 0,
      uncompressedSize: payloadMeta?.uncompressedSize ?? 0,
    });

    return {
      outFile,
      uninstallerPath: uninstExe,
      stubPath: stubExe,
      entries: manifestEntries,
      compression: payloadFormat,
      payloadMeta,
    };
  } finally {
    if (!keepArtifactsDir) {
      await rm(tmpDir, { recursive: true, force: true });
    }
  }
}
