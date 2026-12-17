import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, rm, symlink, unlink } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

/**
 * Locate 7-Zip on Windows (`7z.exe`). Returns null if unavailable so callers
 * cleanly fall back to .NET `System.IO.Compression.ZipFile`.
 */
export function findSevenZip() {
  const candidates = [
    process.env.LUCERN_7Z_PATH,
    'C:\\Program Files\\7-Zip\\7z.exe',
    'C:\\Program Files (x86)\\7-Zip\\7z.exe',
  ].filter(Boolean);
  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate;
  }
  if (process.platform === 'win32') {
    try {
      const found = execFileSync('where.exe', ['7z.exe'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
        .split(/\r?\n/)
        .map(line => line.trim())
        .find(Boolean);
      if (found && existsSync(found)) return found;
    } catch {
      // fall through to .NET ZipFile
    }
  }
  return null;
}

function detectPythonForZip() {
  for (const candidate of ['python3', 'python']) {
    try {
      execFileSync(candidate, ['-c', 'import zipfile'], { stdio: 'ignore' });
      return candidate;
    } catch {
      // try next
    }
  }
  return null;
}

/**
 * Build a Windows Explorer (`zipfldr.dll`) compatible standard non-streaming ZIP
 * archive (Deflate method=8, zero streaming `flag & 0x08` data descriptors)
 * placing the contents of `sourceDir` under `<topLevelName>/` (default `Lucern/`).
 *
 * Avoids `bsdtar --format zip`, whose `flag=0x08` + `create_sys=3` headers and
 * long `Lucern-win32-x64/` prefix caused `0x80004005` on Windows built-in extract.
 */
export async function createWindowsPortableZip({
  sourceDir,
  outZip,
  topLevelName = 'Lucern',
  preferDotNet = false,
} = {}) {
  const resolvedSource = path.resolve(sourceDir);
  const resolvedOut = path.resolve(outZip);
  if (!topLevelName || /[\\/:*?"<>|]/.test(topLevelName)) {
    throw new Error(`Invalid topLevelName for portable ZIP: ${topLevelName}`);
  }
  await rm(resolvedOut, { force: true });

  if (process.platform === 'win32') {
    const stageParent = await mkdtemp(path.join(os.tmpdir(), 'lucern-winzip-'));
    const junctionPath = path.join(stageParent, topLevelName);
    try {
      // NTFS directory junction: zero file copies, zero EPERM rename on signed EXEs.
      await symlink(resolvedSource, junctionPath, 'junction');
      const sevenZip = preferDotNet ? null : findSevenZip();
      if (sevenZip) {
        execFileSync(
          sevenZip,
          ['a', '-tzip', '-mx=5', '-mm=Deflate', '-y', resolvedOut, topLevelName],
          { cwd: stageParent, stdio: 'inherit', windowsHide: true },
        );
        return { engine: '7z', outZip: resolvedOut, topLevelName };
      }
      // Fallback: built-in .NET System.IO.Compression.ZipFile (non-streaming Deflate, flag=0x0).
      const psScript = [
        "$ErrorActionPreference = 'Stop'",
        'Add-Type -AssemblyName System.IO.Compression.FileSystem',
        '[System.IO.Compression.ZipFile]::CreateFromDirectory($env:LUCERN_ZIP_SRC, $env:LUCERN_ZIP_OUT, [System.IO.Compression.CompressionLevel]::Optimal, $true)',
      ].join('; ');
      execFileSync(
        'powershell.exe',
        ['-NoProfile', '-NonInteractive', '-Command', psScript],
        {
          env: { ...process.env, LUCERN_ZIP_SRC: junctionPath, LUCERN_ZIP_OUT: resolvedOut },
          stdio: 'inherit',
          windowsHide: true,
        },
      );
      return { engine: 'dotnet-zipfile', outZip: resolvedOut, topLevelName };
    } finally {
      // Unlink junction ONLY (never recursively traverse into resolvedSource).
      try {
        await unlink(junctionPath);
      } catch {
        try {
          await rm(junctionPath, { recursive: false, force: true });
        } catch {
          // best effort
        }
      }
      await rm(stageParent, { recursive: true, force: true });
    }
  }

  // Non-Windows host (e.g. macOS/Linux unit tests): Python stdlib zipfile emits
  // standard non-streaming Deflate (flag=0x0) matching Windows zipfldr.dll.
  const py = detectPythonForZip();
  if (!py) {
    throw new Error('Python 3 with stdlib zipfile is required to build portable ZIP on non-Windows hosts');
  }
  const pyCode = [
    'import os, sys, zipfile',
    'src, out_zip, prefix = sys.argv[1], sys.argv[2], sys.argv[3]',
    'with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:',
    '    for root, dirs, files in os.walk(src):',
    '        dirs.sort()',
    '        for fn in sorted(files):',
    '            fp = os.path.join(root, fn)',
    '            rel = os.path.relpath(fp, src).replace("\\\\", "/")',
    '            zf.write(fp, f"{prefix}/{rel}")',
  ].join('\n');
  execFileSync(py, ['-c', pyCode, resolvedSource, resolvedOut, topLevelName], { stdio: 'inherit' });
  return { engine: 'python-zipfile', outZip: resolvedOut, topLevelName };
}
