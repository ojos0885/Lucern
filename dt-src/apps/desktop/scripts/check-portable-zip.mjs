import { open, readdir } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const PORTABLE_ZIP_LIMITS = Object.freeze({
  expectedPrefix: 'Lucern/',
  maxEntryPathLen: 160,
  allowedMethods: Object.freeze([0, 8]), // STORE (0) and DEFLATE (8) for Windows zipfldr.dll
  forbiddenSubstrings: Object.freeze([
    'resources/runtime/node/',
    'site-packages/pip/',
    'pil/_avif',
    'litellm/proxy/_experimental/out/',
    'litellm/proxy/swagger/',
    'litellm/proxy/db/',
    'litellm/proxy/management_endpoints/',
    'litellm/proxy/proxy_server.py',
    'litellm/rust_bridge/_native.pyd',
    'core/assets/figs/',
    'botocore/data/license-manager-linux-subscriptions/',
    'anthropic/types/beta/organization/',
  ]),
});

const SIG_EOCD = 0x06054b50;
const SIG_ZIP64_LOCATOR = 0x07064b50;
const SIG_ZIP64_EOCD = 0x06064b50;
const SIG_CD_HEADER = 0x02014b50;

/**
 * Read every entry header from a ZIP Central Directory without external tools.
 * Supports both classic ZIP32 and ZIP64 End-of-Central-Directory records.
 */
export async function readZipCentralDirectory(zipPath) {
  const fh = await open(zipPath, 'r');
  try {
    const { size } = await fh.stat();
    if (size < 22) throw new Error(`${path.basename(zipPath)} is too small to be a valid ZIP archive`);

    const tailLen = Math.min(size, 65535 + 22);
    const tail = Buffer.alloc(tailLen);
    await fh.read(tail, 0, tailLen, size - tailLen);

    let eocdPos = -1;
    for (let i = tailLen - 22; i >= 0; i -= 1) {
      if (tail.readUInt32LE(i) === SIG_EOCD) {
        eocdPos = i;
        break;
      }
    }
    if (eocdPos < 0) throw new Error(`Missing ZIP EOCD signature in ${path.basename(zipPath)}`);

    let entryCount = tail.readUInt16LE(eocdPos + 10);
    let cdSize = tail.readUInt32LE(eocdPos + 12);
    let cdOffset = tail.readUInt32LE(eocdPos + 16);

    // Handle ZIP64 when any classic field is maxed out.
    if (entryCount === 0xffff || cdSize === 0xffffffff || cdOffset === 0xffffffff) {
      const locatorAbs = size - tailLen + eocdPos - 20;
      if (locatorAbs < 0) throw new Error('Malformed ZIP64 locator offset');
      const loc = Buffer.alloc(20);
      await fh.read(loc, 0, 20, locatorAbs);
      if (loc.readUInt32LE(0) !== SIG_ZIP64_LOCATOR) {
        throw new Error('Missing ZIP64 EOCD locator');
      }
      const z64Offset = Number(loc.readBigUInt64LE(8));
      const z64 = Buffer.alloc(56);
      await fh.read(z64, 0, 56, z64Offset);
      if (z64.readUInt32LE(0) !== SIG_ZIP64_EOCD) {
        throw new Error('Missing ZIP64 EOCD record');
      }
      entryCount = Number(z64.readBigUInt64LE(32));
      cdSize = Number(z64.readBigUInt64LE(40));
      cdOffset = Number(z64.readBigUInt64LE(48));
    }

    const cdBuf = Buffer.alloc(cdSize);
    await fh.read(cdBuf, 0, cdSize, cdOffset);

    const entries = [];
    let pos = 0;
    while (pos < cdSize) {
      if (pos + 46 > cdSize || cdBuf.readUInt32LE(pos) !== SIG_CD_HEADER) {
        throw new Error(`Corrupt Central Directory entry at offset ${pos}`);
      }
      const versionMadeBy = cdBuf.readUInt16LE(pos + 4);
      const flagBits = cdBuf.readUInt16LE(pos + 8);
      const method = cdBuf.readUInt16LE(pos + 10);
      const nameLen = cdBuf.readUInt16LE(pos + 28);
      const extraLen = cdBuf.readUInt16LE(pos + 30);
      const commentLen = cdBuf.readUInt16LE(pos + 32);
      const name = cdBuf.subarray(pos + 46, pos + 46 + nameLen).toString('utf8');
      entries.push({
        name,
        flagBits,
        method,
        createSystem: (versionMadeBy >> 8) & 0xff,
        isDir: name.endsWith('/'),
      });
      pos += 46 + nameLen + extraLen + commentLen;
    }
    return { entryCount: entries.length, declaredEntryCount: entryCount, entries };
  } finally {
    await fh.close();
  }
}

export async function auditPortableZip(zipPath, limits = PORTABLE_ZIP_LIMITS) {
  const { entries } = await readZipCentralDirectory(zipPath);
  const allowed = new Set(limits.allowedMethods ?? PORTABLE_ZIP_LIMITS.allowedMethods);
  const expectedPrefix = limits.expectedPrefix ?? PORTABLE_ZIP_LIMITS.expectedPrefix;
  const maxAllowed = Number(limits.maxEntryPathLen ?? PORTABLE_ZIP_LIMITS.maxEntryPathLen);
  const forbidden = limits.forbiddenSubstrings ?? PORTABLE_ZIP_LIMITS.forbiddenSubstrings;

  let fileCount = 0;
  let maxEntryPathLen = 0;
  let longestEntry = '';
  const streamingEntries = [];
  const badMethods = [];
  const badPrefixes = [];
  const overLength = [];
  const forbiddenHits = [];

  for (const entry of entries) {
    const normalized = entry.name.replaceAll('\\', '/');
    if (!entry.isDir) fileCount += 1;
    if (normalized.length > maxEntryPathLen) {
      maxEntryPathLen = normalized.length;
      longestEntry = normalized;
    }
    if ((entry.flagBits & 0x0008) !== 0) {
      if (streamingEntries.length < 10) streamingEntries.push(normalized);
    }
    if (!allowed.has(entry.method)) {
      if (badMethods.length < 10) badMethods.push(`${normalized} (method=${entry.method})`);
    }
    if (expectedPrefix && !normalized.startsWith(expectedPrefix)) {
      if (badPrefixes.length < 10) badPrefixes.push(normalized);
    }
    if (normalized.length > maxAllowed) {
      if (overLength.length < 10) overLength.push(`[${normalized.length}] ${normalized}`);
    }
    const lower = normalized.toLowerCase();
    for (const sub of forbidden) {
      if (lower.includes(sub.toLowerCase())) {
        if (forbiddenHits.length < 10) forbiddenHits.push(normalized);
        break;
      }
    }
  }

  const failures = [];
  if (fileCount === 0) failures.push('Portable ZIP contains 0 files');
  if (streamingEntries.length > 0) {
    failures.push(`Found streaming flag=0x08 entries (bsdtar incompatible with Windows zipfldr.dll): ${streamingEntries[0]}`);
  }
  if (badMethods.length > 0) {
    failures.push(`Found unsupported compression method (must be STORE=0 or DEFLATE=8): ${badMethods[0]}`);
  }
  if (badPrefixes.length > 0) {
    failures.push(`Entries must live under '${expectedPrefix}': ${badPrefixes[0]}`);
  }
  if (overLength.length > 0) {
    failures.push(`Max entry path length ${maxEntryPathLen} exceeds ceiling ${maxAllowed}: ${overLength[0]}`);
  }
  if (forbiddenHits.length > 0) {
    failures.push(`Found unpruned bloated/long-path asset: ${forbiddenHits[0]}`);
  }

  return {
    zipPath: path.resolve(zipPath),
    entryCount: entries.length,
    fileCount,
    maxEntryPathLen,
    longestEntry,
    streamingEntriesCount: streamingEntries.length,
    failures,
    passed: failures.length === 0,
  };
}

export async function checkPortableZipsInDir(outDir, limits = PORTABLE_ZIP_LIMITS) {
  const resolved = path.resolve(outDir);
  const items = await readdir(resolved, { withFileTypes: true });
  const zips = items
    .filter(e => e.isFile() && e.name.endsWith('-Portable.zip'))
    .map(e => path.join(resolved, e.name));
  const reports = [];
  for (const z of zips) {
    reports.push(await auditPortableZip(z, limits));
  }
  return {
    outDir: resolved,
    checked: reports,
    passed: reports.length > 0 && reports.every(r => r.passed),
  };
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const target = process.argv[2] || path.resolve('out');
  const isZipFile = target.toLowerCase().endsWith('.zip');
  const report = isZipFile ? await auditPortableZip(target) : await checkPortableZipsInDir(target);
  console.log(JSON.stringify(report, null, 2));
  if (!report.passed) {
    process.exitCode = 1;
  }
}
