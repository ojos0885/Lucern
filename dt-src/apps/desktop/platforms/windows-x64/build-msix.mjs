import { execFileSync } from 'node:child_process';
import { access, mkdir, mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { STORE_PACKAGE_IDENTITY, STORE_SENTINEL_FILE, toMsixVersion } from '../../src/store-channel.mjs';

function escapeXml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');
}

/**
 * Locate a Windows 10/11 SDK x64 executable (makeappx.exe, makepri.exe, signtool.exe)
 * from the newest installed Windows Kits directory.
 */
export async function findWindowsSdkTool(toolName) {
  const roots = [
    path.join(process.env['ProgramFiles(x86)'] ?? 'C:\\Program Files (x86)', 'Windows Kits', '10', 'bin'),
    path.join(process.env.ProgramFiles ?? 'C:\\Program Files', 'Windows Kits', '10', 'bin'),
  ];
  for (const binRoot of roots) {
    let entries;
    try {
      entries = await readdir(binRoot, { withFileTypes: true });
    } catch {
      continue;
    }
    const versions = entries
      .filter(entry => entry.isDirectory() && /^\d+\.\d+\.\d+\.\d+$/.test(entry.name))
      .map(entry => entry.name)
      .sort((a, b) => {
        const pa = a.split('.').map(Number);
        const pb = b.split('.').map(Number);
        for (let i = 0; i < 4; i++) {
          if (pa[i] !== pb[i]) return pb[i] - pa[i];
        }
        return 0;
      });
    for (const ver of versions) {
      const candidate = path.join(binRoot, ver, 'x64', toolName);
      try {
        await access(candidate);
        return candidate;
      } catch {
        // try older SDK version
      }
    }
  }
  return null;
}

/**
 * Generate a Microsoft Store-compliant AppxManifest.xml for the Desktop Bridge
 * (Electron + bundled Python/Node local runtime) package.
 */
export function buildAppxManifestXml({
  version,
  identity = STORE_PACKAGE_IDENTITY,
  executable = 'app\\Lucern.exe',
  description = 'Lucern — Local-first AI textbook reader, SymPy math verifier, and interactive study workspace.',
  arch = 'x64',
} = {}) {
  const msixVersion = toMsixVersion(version);
  return `<?xml version="1.0" encoding="utf-8"?>
<Package
  xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap rescap">
  <Identity
    Name="${escapeXml(identity.name)}"
    Publisher="${escapeXml(identity.publisher)}"
    Version="${escapeXml(msixVersion)}"
    ProcessorArchitecture="${escapeXml(arch)}" />
  <Properties>
    <DisplayName>${escapeXml(identity.displayName)}</DisplayName>
    <PublisherDisplayName>${escapeXml(identity.publisherDisplayName)}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="zh-cn" />
    <Resource Language="en-us" />
  </Resources>
  <Applications>
    <Application
      Id="${escapeXml(identity.appId || 'Lucern')}"
      Executable="${escapeXml(executable)}"
      EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements
        DisplayName="${escapeXml(identity.displayName)}"
        Description="${escapeXml(description)}"
        BackgroundColor="transparent"
        Square150x150Logo="Assets\\Square150x150Logo.png"
        Square44x44Logo="Assets\\Square44x44Logo.png">
        <uap:DefaultTile
          Wide310x150Logo="Assets\\Wide310x150Logo.png"
          Square71x71Logo="Assets\\SmallTile.png"
          Square310x310Logo="Assets\\LargeTile.png"
          ShortName="${escapeXml(identity.displayName)}">
          <uap:ShowNameOnTiles>
            <uap:ShowOn Tile="square150x150Logo" />
            <uap:ShowOn Tile="wide310x150Logo" />
            <uap:ShowOn Tile="square310x310Logo" />
          </uap:ShowNameOnTiles>
        </uap:DefaultTile>
      </uap:VisualElements>
      <Extensions>
        <uap:Extension Category="windows.protocol">
          <uap:Protocol Name="lucern">
            <uap:DisplayName>${escapeXml(identity.displayName)}</uap:DisplayName>
          </uap:Protocol>
        </uap:Extension>
        <uap:Extension Category="windows.fileTypeAssociation">
          <uap:FileTypeAssociation Name="pdf">
            <uap:DisplayName>${escapeXml(identity.displayName)} PDF</uap:DisplayName>
            <uap:SupportedFileTypes>
              <uap:FileType ContentType="application/pdf">.pdf</uap:FileType>
            </uap:SupportedFileTypes>
          </uap:FileTypeAssociation>
        </uap:Extension>
      </Extensions>
    </Application>
  </Applications>
  <Capabilities>
    <Capability Name="internetClient" />
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
`;
}

/**
 * Minimal MakePri config indexing from the dedicated PRI staging root so
 * Assets\*.scale-*.png resolve under exact package-relative URIs (Assets\StoreLogo.png, etc.).
 */
export function buildPriConfigXml() {
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<resources targetOsVersion="10.0.0" majorVersion="1">
  <index root="\\" startIndexAt="\\">
    <default>
      <qualifier name="Language" value="zh-cn" />
      <qualifier name="Contrast" value="standard" />
      <qualifier name="Scale" value="200" />
      <qualifier name="HomeRegion" value="001" />
      <qualifier name="TargetSize" value="256" />
      <qualifier name="LayoutDirection" value="LTR" />
      <qualifier name="DXFeatureLevel" value="DX9" />
      <qualifier name="Configuration" value="" />
      <qualifier name="AlternateForm" value="" />
      <qualifier name="Platform" value="UAP" />
    </default>
    <indexer-config type="folder" foldernameAsQualifier="true" filenameAsQualifier="true" qualifierDelimiter="." />
  </index>
</resources>
`;
}

const MSIX_ASSET_SPECS = [
  // StoreLogo (50x50 base) — qualified scale files resolve Assets\StoreLogo.png via resources.pri
  ['StoreLogo.scale-100.png', 50, 50, 0.06],
  ['StoreLogo.scale-125.png', 63, 63, 0.06],
  ['StoreLogo.scale-150.png', 75, 75, 0.06],
  ['StoreLogo.scale-200.png', 100, 100, 0.06],
  ['StoreLogo.scale-400.png', 200, 200, 0.06],
  // Square44x44Logo (app list & taskbar)
  ['Square44x44Logo.scale-100.png', 44, 44, 0.04],
  ['Square44x44Logo.scale-125.png', 55, 55, 0.04],
  ['Square44x44Logo.scale-150.png', 66, 66, 0.04],
  ['Square44x44Logo.scale-200.png', 88, 88, 0.04],
  ['Square44x44Logo.scale-400.png', 176, 176, 0.04],
  // Target-size & unplated taskbar icons (full-bleed for sharp Windows 11 taskbar)
  ['Square44x44Logo.targetsize-16.png', 16, 16, 0.0],
  ['Square44x44Logo.targetsize-24.png', 24, 24, 0.0],
  ['Square44x44Logo.targetsize-32.png', 32, 32, 0.0],
  ['Square44x44Logo.targetsize-48.png', 48, 48, 0.0],
  ['Square44x44Logo.targetsize-256.png', 256, 256, 0.0],
  ['Square44x44Logo.altform-unplated_targetsize-16.png', 16, 16, 0.0],
  ['Square44x44Logo.altform-unplated_targetsize-24.png', 24, 24, 0.0],
  ['Square44x44Logo.altform-unplated_targetsize-32.png', 32, 32, 0.0],
  ['Square44x44Logo.altform-unplated_targetsize-48.png', 48, 48, 0.0],
  ['Square44x44Logo.altform-unplated_targetsize-256.png', 256, 256, 0.0],
  // SmallTile (71x71)
  ['SmallTile.scale-100.png', 71, 71, 0.10],
  ['SmallTile.scale-200.png', 142, 142, 0.10],
  // Square150x150Logo (Medium Tile)
  ['Square150x150Logo.scale-100.png', 150, 150, 0.14],
  ['Square150x150Logo.scale-125.png', 188, 188, 0.14],
  ['Square150x150Logo.scale-150.png', 225, 225, 0.14],
  ['Square150x150Logo.scale-200.png', 300, 300, 0.14],
  ['Square150x150Logo.scale-400.png', 600, 600, 0.14],
  // Wide310x150Logo (Wide Tile)
  ['Wide310x150Logo.scale-100.png', 310, 150, 0.14],
  ['Wide310x150Logo.scale-200.png', 620, 300, 0.14],
  // LargeTile (310x310)
  ['LargeTile.scale-100.png', 310, 310, 0.16],
  ['LargeTile.scale-200.png', 620, 620, 0.16],
];

/**
 * Render all required MSIX PNG tiles/logos using Windows built-in .NET System.Drawing
 * (zero third-party image dependencies on local Windows or GitHub windows-2025 runners).
 */
export async function generateStoreAssets({ iconPath, assetsDir }) {
  await mkdir(assetsDir, { recursive: true });
  const specJson = JSON.stringify(MSIX_ASSET_SPECS);
  const psScript = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$iconPath = $args[0]
$assetsDir = $args[1]
$specs = ConvertFrom-Json $args[2]
$src = [System.Drawing.Image]::FromFile($iconPath)
try {
  foreach ($item in $specs) {
    $name = [string]$item[0]
    $w = [int]$item[1]
    $h = [int]$item[2]
    $pad = [double]$item[3]
    $bmp = New-Object System.Drawing.Bitmap($w, $h, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    try {
      $g = [System.Drawing.Graphics]::FromImage($bmp)
      try {
        $g.Clear([System.Drawing.Color]::Transparent)
        $g.CompositingMode = [System.Drawing.Drawing2D.CompositingMode]::SourceOver
        $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $minDim = [Math]::Min($w, $h)
        $drawSize = [Math]::Max(1, [int][Math]::Round($minDim * (1.0 - 2.0 * $pad)))
        $dx = [int][Math]::Floor(($w - $drawSize) / 2.0)
        $dy = [int][Math]::Floor(($h - $drawSize) / 2.0)
        $attr = New-Object System.Drawing.Imaging.ImageAttributes
        try {
          $attr.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
          $destRect = New-Object System.Drawing.Rectangle($dx, $dy, $drawSize, $drawSize)
          $g.DrawImage($src, $destRect, 0, 0, $src.Width, $src.Height, [System.Drawing.GraphicsUnit]::Pixel, $attr)
        } finally {
          $attr.Dispose()
        }
      } finally {
        $g.Dispose()
      }
      $outPath = Join-Path $assetsDir $name
      $bmp.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
    } finally {
      $bmp.Dispose()
    }
  }
} finally {
  $src.Dispose()
}
`;
  const scriptFile = path.join(path.dirname(assetsDir), 'render-assets.ps1');
  await writeFile(scriptFile, psScript, 'utf8');
  try {
    execFileSync(
      'powershell.exe',
      ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptFile, iconPath, assetsDir, specJson],
      { stdio: 'inherit' },
    );
  } finally {
    await rm(scriptFile, { force: true });
  }
}

async function walkFiles(rootDir, currentDir = rootDir, list = []) {
  const entries = await readdir(currentDir, { withFileTypes: true });
  entries.sort((a, b) => Buffer.compare(Buffer.from(a.name, 'utf8'), Buffer.from(b.name, 'utf8')));
  for (const entry of entries) {
    const fullPath = path.join(currentDir, entry.name);
    if (entry.isDirectory()) {
      await walkFiles(rootDir, fullPath, list);
    } else if (entry.isFile()) {
      const rel = path.relative(rootDir, fullPath);
      list.push({ fullPath, rel });
    }
  }
  return list;
}

/**
 * Create a MakeAppx /f mapping file for the Microsoft Store MSIX package.
 *
 * MSIX uses Open Packaging Conventions (OPC / ECMA-376), which forbids `[` and `]`
 * in package part URIs (Next.js App Router dynamic routes like `[section]` and
 * python-docx `[Content_Types].xml`). Therefore the MSIX ships the Electron shell
 * alongside the official Ed25519-signed seed payload in `resources/seed/`
 * (excluding pre-expanded `resources/runtime/`), which Lucern's native
 * `installBundle()` verifies and unpacks locally into `%LOCALAPPDATA%\Lucern\runtimes\`
 * on first launch.
 *
 * When `msixSeedDir` is supplied, fixed-name uncompressed deterministic tar layers
 * (`runtime-base.dat`, `app-payload.dat`) and their signed layered `runtime.json` are
 * mapped into `app\resources\seed\`, allowing MakeAppx to compress independent 64 KiB
 * Deflate blocks and enabling Microsoft Store block-level differential updates.
 */
export async function buildMappingFile({
  manifestPath,
  priPath,
  assetsDir,
  sourceDir,
  sentinelFile,
  seedArchivePath,
  msixSeedDir,
  mapFile,
}) {
  const lines = ['[Files]'];
  lines.push(`"${manifestPath}" "AppxManifest.xml"`);
  if (priPath) {
    lines.push(`"${priPath}" "resources.pri"`);
  }
  const assetFiles = await walkFiles(assetsDir);
  for (const { fullPath, rel } of assetFiles) {
    lines.push(`"${fullPath}" "Assets\\${rel.replaceAll('/', '\\')}"`);
  }
  lines.push(`"${sentinelFile}" "app\\resources\\${STORE_SENTINEL_FILE}"`);
  if (msixSeedDir) {
    const seedFiles = await walkFiles(msixSeedDir);
    for (const { fullPath, rel } of seedFiles) {
      lines.push(`"${fullPath}" "app\\resources\\seed\\${rel.replaceAll('/', '\\')}"`);
    }
  } else if (seedArchivePath) {
    lines.push(`"${seedArchivePath}" "app\\resources\\seed\\${path.basename(seedArchivePath)}"`);
  }

  const appFiles = await walkFiles(sourceDir);
  for (const { fullPath, rel } of appFiles) {
    const normalized = rel.replaceAll('/', '\\');
    const lower = normalized.toLowerCase();
    // Never ship portable sentinel, duplicate store sentinel, or pre-expanded runtime in MSIX.
    if (lower === 'lucern.portable') continue;
    if (lower === `resources\\${STORE_SENTINEL_FILE}`) continue;
    if (lower === 'resources\\runtime' || lower.startsWith('resources\\runtime\\')) continue;
    if (msixSeedDir && (lower === 'resources\\seed' || lower.startsWith('resources\\seed\\'))) continue;
    if (seedArchivePath && lower === `resources\\seed\\${path.basename(seedArchivePath).toLowerCase()}`) continue;
    lines.push(`"${fullPath}" "app\\${normalized}"`);
  }
  await writeFile(mapFile, lines.join('\r\n') + '\r\n', 'utf8');
  return lines.length - 1;
}

/**
 * Build an unsigned Microsoft Store-ready .msix package from an already-assembled
 * Electron app directory (out/Lucern-win32-x64) and sealed signed runtime seed.
 */
export async function buildWindowsStoreMsix({
  sourceDir,
  seedArchivePath,
  msixSeedDir,
  outFile,
  iconPath,
  version,
  identity = STORE_PACKAGE_IDENTITY,
  arch = 'x64',
}) {
  const makeappx = await findWindowsSdkTool('makeappx.exe');
  if (!makeappx) {
    throw new Error('Windows SDK makeappx.exe not found; cannot build MSIX package.');
  }
  if (!msixSeedDir && !seedArchivePath) {
    throw new Error('Either msixSeedDir or seedArchivePath is required to pack the signed core into MSIX.');
  }
  const makepri = await findWindowsSdkTool('makepri.exe');

  const stageDir = await mkdtemp(path.join(os.tmpdir(), 'lucern-msix-'));
  try {
    // Isolate Assets\ under priRoot so makepri indexes ONLY Assets\ while preserving
    // the "Assets\" prefix in resources.pri (Files/Assets/StoreLogo.png, etc.).
    const priRoot = path.join(stageDir, 'pri-root');
    const assetsDir = path.join(priRoot, 'Assets');
    const manifestPath = path.join(stageDir, 'AppxManifest.xml');
    const sentinelFile = path.join(stageDir, STORE_SENTINEL_FILE);
    const mapFile = path.join(stageDir, 'mapping.txt');

    await generateStoreAssets({ iconPath, assetsDir });
    await writeFile(manifestPath, buildAppxManifestXml({ version, identity, arch }), 'utf8');
    await writeFile(
      sentinelFile,
      JSON.stringify({
        channel: 'microsoft-store',
        storeId: identity.storeId,
        identityName: identity.name,
        version: toMsixVersion(version),
      }, null, 2) + '\n',
      'utf8',
    );

    let priPath = null;
    if (makepri) {
      const priConfig = path.join(stageDir, 'priconfig.xml');
      priPath = path.join(stageDir, 'resources.pri');
      await writeFile(priConfig, buildPriConfigXml(), 'utf8');
      execFileSync(
        makepri,
        ['new', '/pr', priRoot, '/cf', priConfig, '/mn', manifestPath, '/of', priPath, '/o'],
        { stdio: 'inherit' },
      );
    }

    const mappedCount = await buildMappingFile({
      manifestPath,
      priPath,
      assetsDir,
      sourceDir,
      sentinelFile,
      seedArchivePath,
      msixSeedDir,
      mapFile,
    });
    await mkdir(path.dirname(outFile), { recursive: true });
    await rm(outFile, { force: true });
    execFileSync(makeappx, ['pack', '/f', mapFile, '/p', outFile, '/o'], { stdio: 'inherit' });
    return { outFile, mappedCount, msixVersion: toMsixVersion(version), hasPri: Boolean(priPath) };
  } finally {
    await rm(stageDir, { recursive: true, force: true });
  }
}
