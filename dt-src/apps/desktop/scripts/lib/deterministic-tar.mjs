import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import { lstat, mkdir, readdir, readlink } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import { gzip } from 'node:zlib';

const gzipAsync = promisify(gzip);
const DEFAULT_GZIP_MEMBER_BYTES = 512 * 1024;
const DEFAULT_GZIP_LEVEL = 6;

const BLOCK_SIZE = 512;
const ZERO_BLOCK = Buffer.alloc(BLOCK_SIZE);
const EOF_TRAILER = Buffer.alloc(BLOCK_SIZE * 2);
const CHUNK_SIZE = 256 * 1024;
const EXEC_EXT_RE = /\.(?:exe|dll|pyd|cmd|bat|ps1|sh|so|dylib)$/i;

const utf8Compare = (a, b) => Buffer.compare(Buffer.from(a, 'utf8'), Buffer.from(b, 'utf8'));

function writeOctal(buf, offset, length, value) {
  const digits = Math.max(0, Math.floor(value)).toString(8);
  if (digits.length > length - 1) {
    throw new Error(`Tar octal field overflow: ${value} does not fit in ${length - 1} digits`);
  }
  const padded = digits.padStart(length - 1, '0');
  buf.write(padded, offset, length - 1, 'ascii');
  buf[offset + length - 1] = 0;
}

function needsPax(value) {
  return Buffer.byteLength(value, 'utf8') > 100 || /[^\x20-\x7e]/.test(value);
}

function asciiFallback(value, maxBytes = 100) {
  const clean = value.replace(/[^\x20-\x7e]/g, '_');
  return clean.length <= maxBytes ? clean : clean.slice(0, maxBytes);
}

function encodePaxRecord(key, value) {
  const body = ` ${key}=${value}\n`;
  const bodyBytes = Buffer.byteLength(body, 'utf8');
  let total = bodyBytes + String(bodyBytes).length;
  while (bodyBytes + String(total).length !== total) {
    total = bodyBytes + String(total).length;
  }
  return Buffer.from(`${total}${body}`, 'utf8');
}

function buildUstarHeader({ name, mode, size, typeflag, linkname = '' }) {
  const header = Buffer.alloc(BLOCK_SIZE);
  header.write(name, 0, Math.min(100, Buffer.byteLength(name, 'utf8')), 'utf8');
  writeOctal(header, 100, 8, mode);
  writeOctal(header, 108, 8, 0); // uid = 0
  writeOctal(header, 116, 8, 0); // gid = 0
  writeOctal(header, 124, 12, size);
  writeOctal(header, 136, 12, 0); // mtime = 0 (deterministic)
  header.fill(0x20, 148, 156); // checksum placeholder
  header[156] = typeflag.charCodeAt(0);
  if (linkname) {
    header.write(linkname, 157, Math.min(100, Buffer.byteLength(linkname, 'utf8')), 'utf8');
  }
  header.write('ustar\0', 257, 6, 'ascii');
  header.write('00', 263, 2, 'ascii');
  writeOctal(header, 329, 8, 0); // devmajor = 0
  writeOctal(header, 337, 8, 0); // devminor = 0

  let sum = 0;
  for (let i = 0; i < BLOCK_SIZE; i += 1) sum += header[i];
  const sumDigits = sum.toString(8).padStart(6, '0');
  header.write(sumDigits, 148, 6, 'ascii');
  header[154] = 0;
  header[155] = 0x20;
  return header;
}

function writeBuf(stream, hash, buf) {
  hash.update(buf);
  if (stream.write(buf)) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const onDrain = () => { cleanup(); resolve(); };
    const onError = err => { cleanup(); reject(err); };
    const cleanup = () => {
      stream.off('drain', onDrain);
      stream.off('error', onError);
    };
    stream.once('drain', onDrain);
    stream.once('error', onError);
  });
}

async function writePaxIfNeeded(writeFn, relPath, linkTarget = '') {
  const records = [];
  if (needsPax(relPath)) records.push(encodePaxRecord('path', relPath));
  if (linkTarget && needsPax(linkTarget)) records.push(encodePaxRecord('linkpath', linkTarget));
  if (records.length === 0) return;
  const payload = Buffer.concat(records);
  if (payload.length > 65536) {
    throw new Error(`PAX header exceeds 64 KiB safety limit for ${relPath}`);
  }
  const paxHeader = buildUstarHeader({
    name: asciiFallback(`PaxHeaders/${path.posix.basename(relPath)}`, 100),
    mode: 0o644,
    size: payload.length,
    typeflag: 'x',
  });
  await writeFn(paxHeader);
  await writeFn(payload);
  const pad = (BLOCK_SIZE - (payload.length % BLOCK_SIZE)) % BLOCK_SIZE;
  if (pad) await writeFn(ZERO_BLOCK.subarray(0, pad));
}

async function collectSubtree(sourceDir, topEntries) {
  const items = [];
  const walk = async (absDir, relPrefix) => {
    const entries = await readdir(absDir, { withFileTypes: true });
    entries.sort((a, b) => utf8Compare(a.name, b.name));
    for (const entry of entries) {
      const absPath = path.join(absDir, entry.name);
      const relPath = relPrefix ? `${relPrefix}/${entry.name}` : entry.name;
      const st = await lstat(absPath);
      if (st.isSymbolicLink()) {
        let target = await readlink(absPath);
        if (path.isAbsolute(target)) {
          target = path.relative(path.dirname(absPath), target);
        }
        target = target.split(path.sep).join('/');
        items.push({ kind: 'symlink', relPath, absPath, size: 0, mode: 0o777, linkTarget: target });
      } else if (st.isDirectory()) {
        items.push({ kind: 'dir', relPath, absPath, size: 0, mode: 0o755 });
        await walk(absPath, relPath);
      } else if (st.isFile()) {
        const executable = Boolean(st.mode & 0o111) || EXEC_EXT_RE.test(entry.name);
        items.push({ kind: 'file', relPath, absPath, size: st.size, mode: executable ? 0o755 : 0o644 });
      }
    }
  };

  const sortedTop = [...topEntries].sort(utf8Compare);
  for (const name of sortedTop) {
    const absPath = path.join(sourceDir, name);
    const st = await lstat(absPath);
    const relPath = name.split(path.sep).join('/');
    if (st.isSymbolicLink()) {
      let target = await readlink(absPath);
      if (path.isAbsolute(target)) {
        target = path.relative(path.dirname(absPath), target);
      }
      target = target.split(path.sep).join('/');
      items.push({ kind: 'symlink', relPath, absPath, size: 0, mode: 0o777, linkTarget: target });
    } else if (st.isDirectory()) {
      items.push({ kind: 'dir', relPath, absPath, size: 0, mode: 0o755 });
      await walk(absPath, relPath);
    } else if (st.isFile()) {
      const executable = Boolean(st.mode & 0o111) || EXEC_EXT_RE.test(name);
      items.push({ kind: 'file', relPath, absPath, size: st.size, mode: executable ? 0o755 : 0o644 });
    }
  }
  return items;
}

/**
 * Assign deterministic stability buckets (0 = most stable -> 4 = changes every release)
 * for MSIX `app-payload.tar` so MakeAppx 64 KiB Deflate blocks stay aligned across
 * minor updates.
 *
 * Placing `_desktop_startup.zip` in bucket 1 (right after unchanged vendor/public
 * assets, and BEFORE volatile Python source + `.next`) keeps its `stdlib+site`
 * bytecode prefix at the exact same 64 KiB block offset across releases.
 */
export function msixAppPayloadBucket(relPath) {
  if (
    relPath === 'core/deeptutor/__version__.py' ||
    relPath === 'core/deeptutor/_build_source.json' ||
    relPath === 'BUILD_COMMIT' ||
    relPath === 'BUILD_INFO.json' ||
    relPath === 'PYTHON_DEPENDENCIES.txt'
  ) {
    return 4;
  }
  if (
    relPath === 'web/public' || relPath.startsWith('web/public/') ||
    relPath === 'web/node_modules' || relPath.startsWith('web/node_modules/') ||
    relPath === 'core/assets' || relPath.startsWith('core/assets/') ||
    relPath === 'core/deeptutor/services/practice/assets' ||
    relPath.startsWith('core/deeptutor/services/practice/assets/') ||
    relPath === 'core/requirements' || relPath.startsWith('core/requirements/') ||
    relPath === 'core/shared' || relPath.startsWith('core/shared/') ||
    relPath === 'core/scripts' || relPath.startsWith('core/scripts/') ||
    relPath === 'core/deeptutor_cli' || relPath.startsWith('core/deeptutor_cli/') ||
    (relPath.startsWith('core/') && !relPath.startsWith('core/deeptutor/') && relPath !== 'core/deeptutor')
  ) {
    return 0;
  }
  if (relPath === 'core/deeptutor/_desktop_startup.zip') {
    return 1;
  }
  if (relPath === 'core/deeptutor' || relPath.startsWith('core/deeptutor/')) {
    return 2;
  }
  if (relPath === 'web' || relPath.startsWith('web/')) {
    return 3;
  }
  return 4;
}

/**
 * Assign deterministic stability buckets (0 = most stable -> 5 = changes every release)
 * for full runtime `.tar.gz` archives so independent multi-member RFC 1952 gzip blocks
 * stay bit-for-bit aligned across releases, enabling ~15–20 MiB binary `.delta` patches.
 */
export function runtimeArchiveBucket(relPath) {
  if (relPath === 'python' || relPath.startsWith('python/')) {
    return 0;
  }
  return msixAppPayloadBucket(relPath) + 1;
}

/**
 * Order items deterministically by stability bucket, then lexicographically by UTF-8 path.
 * Each directory receives the minimum bucket of itself and all its descendants so every
 * directory is emitted once before its children without disturbing stable prefix offsets.
 */
function orderEntriesWithBuckets(items, priorityFor) {
  if (!priorityFor) {
    return [...items]
      .sort((a, b) => utf8Compare(a.relPath, b.relPath))
      .map(item => ({ item, bucket: 0 }));
  }
  const dirMinBucket = new Map();
  const rawBucket = new Map();
  for (const item of items) {
    const b = priorityFor(item.relPath);
    rawBucket.set(item.relPath, b);
    if (item.kind === 'dir') {
      const prev = dirMinBucket.get(item.relPath);
      if (prev === undefined || b < prev) dirMinBucket.set(item.relPath, b);
    }
    let parent = path.posix.dirname(item.relPath);
    while (parent && parent !== '.') {
      const prev = dirMinBucket.get(parent);
      if (prev === undefined || b < prev) dirMinBucket.set(parent, b);
      parent = path.posix.dirname(parent);
    }
  }
  const effectiveBucket = item => (
    item.kind === 'dir'
      ? (dirMinBucket.get(item.relPath) ?? rawBucket.get(item.relPath))
      : rawBucket.get(item.relPath)
  );
  return [...items]
    .sort((a, b) => {
      const ba = effectiveBucket(a);
      const bb = effectiveBucket(b);
      if (ba !== bb) return ba - bb;
      return utf8Compare(a.relPath, b.relPath);
    })
    .map(item => ({ item, bucket: effectiveBucket(item) }));
}

async function emitTarEntries(orderedWithBuckets, writeTracked, onBeforeItem = null) {
  for (const { item, bucket } of orderedWithBuckets) {
    if (onBeforeItem) await onBeforeItem(bucket, item);
    if (item.kind === 'dir') {
      await writePaxIfNeeded(writeTracked, item.relPath);
      const header = buildUstarHeader({
        name: asciiFallback(item.relPath, 100),
        mode: item.mode,
        size: 0,
        typeflag: '5',
      });
      await writeTracked(header);
    } else if (item.kind === 'symlink') {
      await writePaxIfNeeded(writeTracked, item.relPath, item.linkTarget);
      const header = buildUstarHeader({
        name: asciiFallback(item.relPath, 100),
        mode: item.mode,
        size: 0,
        typeflag: '2',
        linkname: asciiFallback(item.linkTarget, 100),
      });
      await writeTracked(header);
    } else {
      await writePaxIfNeeded(writeTracked, item.relPath);
      const header = buildUstarHeader({
        name: asciiFallback(item.relPath, 100),
        mode: item.mode,
        size: item.size,
        typeflag: '0',
      });
      await writeTracked(header);
      if (item.size > 0) {
        let written = 0;
        for await (const chunk of createReadStream(item.absPath, { highWaterMark: CHUNK_SIZE })) {
          written += chunk.length;
          await writeTracked(chunk);
        }
        if (written !== item.size) {
          throw new Error(`File size changed while archiving ${item.relPath}`);
        }
        const pad = (BLOCK_SIZE - (item.size % BLOCK_SIZE)) % BLOCK_SIZE;
        if (pad) await writeTracked(ZERO_BLOCK.subarray(0, pad));
      }
    }
  }
  await writeTracked(EOF_TRAILER);
}

/**
 * Create an uncompressed, deterministic POSIX ustar/PAX `.tar` archive fully compatible
 * with `runtime-archive.mjs` (`mtime=0`, `uid=0`, `gid=0`, sorted UTF-8 entries).
 */
function endWriteStream(stream) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const done = err => {
      if (settled) return;
      settled = true;
      stream.off('error', onError);
      stream.off('close', onClose);
      if (err) reject(err);
      else resolve();
    };
    const onError = err => done(err);
    const onClose = () => done(null);
    stream.once('error', onError);
    stream.once('close', onClose);
    stream.end();
  });
}

/**
 * Deterministic gzip-member subgroup key so edits inside one subpackage or web chunk
 * only invalidate that subgroup's RFC 1952 gzip member(s) instead of cascading a byte-offset
 * shift across all subsequent 512 KiB members in `core/` or `web/`.
 */
function gzipMemberGroupKey(bucket, item) {
  const rel = item.relPath;
  const parts = rel.split('/');
  if (rel.startsWith('python/Lib/site-packages/') && parts.length >= 4) {
    return `${bucket}:pypkg:${parts[3]}`;
  }
  if (rel.startsWith('python/lib/') && parts.length >= 5 && parts[2] === 'site-packages') {
    return `${bucket}:pypkg:${parts[3]}`;
  }
  if (rel.startsWith('web/node_modules/') && parts.length >= 3) {
    const pkg = parts[2].startsWith('@') && parts.length >= 4 ? `${parts[2]}/${parts[3]}` : parts[2];
    return `${bucket}:npm:${pkg}`;
  }
  if (rel.startsWith('core/deeptutor/')) {
    if (parts.length >= 4) return `${bucket}:core:${parts[2]}/${parts[3]}`;
    if (parts.length >= 3) return `${bucket}:core:${parts[2]}`;
  }
  if (rel.startsWith('web/.next/')) {
    if (parts.length >= 4) return `${bucket}:next:${parts[2]}/${parts[3]}`;
    if (parts.length >= 3) return `${bucket}:next:${parts[2]}`;
  }
  if (parts.length >= 2) {
    return `${bucket}:${parts[0]}/${parts[1]}`;
  }
  return `${bucket}:${parts[0]}`;
}

export async function createDeterministicTar({
  sourceDir,
  outFile,
  includeEntries = null,
  priorityFor = null,
}) {
  const resolvedSource = path.resolve(sourceDir);
  let topEntries = includeEntries;
  if (!topEntries) {
    topEntries = (await readdir(resolvedSource)).filter(
      name => name !== 'installed.json' && name !== '.verified.tar.gz',
    );
  }
  const collected = await collectSubtree(resolvedSource, topEntries);
  const ordered = orderEntriesWithBuckets(collected, priorityFor);

  await mkdir(path.dirname(outFile), { recursive: true });
  const hash = createHash('sha256');
  const out = createWriteStream(outFile, { highWaterMark: CHUNK_SIZE });
  let bytes = 0;
  const writeTracked = async buf => {
    bytes += buf.length;
    await writeBuf(out, hash, buf);
  };

  try {
    await emitTarEntries(ordered, writeTracked);
    await endWriteStream(out);
  } catch (error) {
    out.destroy();
    throw error;
  }

  return {
    outFile,
    entries: ordered.length,
    bytes,
    sha256: hash.digest('hex'),
  };
}

/**
 * Create a deterministic multi-member RFC 1952 `.tar.gz` archive ordered by stability
 * buckets with independent 512 KiB gzip members (zeroed MTIME, fixed Unix OS byte).
 *
 * Fully standard `.tar.gz` (accepted by `zlib.createGunzip`, `runtime-archive.mjs`,
 * GNU tar, and Windows bsdtar), while keeping unchanged `python/` and vendor/public
 * layers bit-for-bit identical across releases so binary `.delta` patches stay tiny.
 */
export async function createDeterministicTarGz({
  sourceDir,
  outFile,
  includeEntries = null,
  priorityFor = runtimeArchiveBucket,
  memberBytes = DEFAULT_GZIP_MEMBER_BYTES,
  compressionLevel = DEFAULT_GZIP_LEVEL,
}) {
  const resolvedSource = path.resolve(sourceDir);
  const safeMemberBytes = Math.max(64 * 1024, Math.trunc(Number(memberBytes) || DEFAULT_GZIP_MEMBER_BYTES));
  const safeLevel = Math.max(1, Math.min(9, Math.trunc(Number(compressionLevel) || DEFAULT_GZIP_LEVEL)));
  let topEntries = includeEntries;
  if (!topEntries) {
    topEntries = (await readdir(resolvedSource)).filter(
      name => name !== 'installed.json' && name !== '.verified.tar.gz',
    );
  }
  const collected = await collectSubtree(resolvedSource, topEntries);
  const ordered = orderEntriesWithBuckets(collected, priorityFor);

  await mkdir(path.dirname(outFile), { recursive: true });
  const hash = createHash('sha256');
  const out = createWriteStream(outFile, { highWaterMark: CHUNK_SIZE });

  let pendingParts = [];
  let pendingLen = 0;
  let currentGroup = null;
  let uncompressedBytes = 0;
  let compressedBytes = 0;
  let members = 0;
  const isolateFileBytes = Math.min(safeMemberBytes, 128 * 1024);

  const writeMember = async rawMember => {
    if (rawMember.length === 0) return;
    const gz = await gzipAsync(rawMember, { level: safeLevel });
    // Normalize RFC 1952 header MTIME=0 and OS=0x03 (Unix) for cross-platform determinism.
    if (gz.length >= 10) {
      gz[4] = 0;
      gz[5] = 0;
      gz[6] = 0;
      gz[7] = 0;
      gz[9] = 0x03;
    }
    compressedBytes += gz.length;
    members += 1;
    await writeBuf(out, hash, gz);
  };

  const flushPending = async () => {
    if (pendingLen === 0) return;
    const combined = pendingParts.length === 1 ? pendingParts[0] : Buffer.concat(pendingParts, pendingLen);
    pendingParts = [];
    pendingLen = 0;
    await writeMember(combined);
  };

  const writeTracked = async buf => {
    if (buf.length === 0) return;
    uncompressedBytes += buf.length;
    pendingParts.push(buf);
    pendingLen += buf.length;
    while (pendingLen >= safeMemberBytes) {
      const combined = pendingParts.length === 1 ? pendingParts[0] : Buffer.concat(pendingParts, pendingLen);
      const slice = combined.subarray(0, safeMemberBytes);
      const remainder = combined.subarray(safeMemberBytes);
      pendingParts = remainder.length > 0 ? [remainder] : [];
      pendingLen = remainder.length;
      await writeMember(slice);
    }
  };

  try {
    await emitTarEntries(ordered, writeTracked, async (bucket, item) => {
      const group = gzipMemberGroupKey(bucket, item);
      const isLargeVolatileFile = bucket >= 2 && item.kind === 'file' && item.size >= isolateFileBytes;
      if (currentGroup !== null && (group !== currentGroup || isLargeVolatileFile)) {
        await flushPending();
      }
      currentGroup = isLargeVolatileFile ? `${group}#file:${item.relPath}` : group;
    });
    await flushPending();
    await endWriteStream(out);
  } catch (error) {
    out.destroy();
    throw error;
  }

  return {
    outFile,
    entries: ordered.length,
    uncompressedBytes,
    bytes: compressedBytes,
    members,
    sha256: hash.digest('hex'),
  };
}

/**
 * Build the two fixed-name uncompressed deterministic MSIX seed layers from an
 * assembled desktop runtime directory:
 *   1. `runtime-base.dat`: `python/` only (omits `node/`, since MSIX uses Electron's
 *      embedded Node via `ELECTRON_RUN_AS_NODE=1`).
 *   2. `app-payload.dat`: `core/`, `web/`, and root build metadata ordered from most
 *      stable to most volatile for optimal MakeAppx 64 KiB block-level delta reuse.
 *
 * Note: `.dat` (rather than `.tar`) is intentional — Windows SDK `makeappx.exe` skips
 * Deflate compression for `.tar` extensions (storing them uncompressed), whereas `.dat`
 * receives independent 64 KiB Deflate block compression recorded in `AppxBlockMap.xml`.
 */
export async function buildMsixRuntimeLayers({ runtimeDir, outDir }) {
  const resolvedRuntime = path.resolve(runtimeDir);
  const topNames = (await readdir(resolvedRuntime)).sort(utf8Compare);
  if (!topNames.includes('python')) {
    throw new Error(`Runtime directory missing python/: ${resolvedRuntime}`);
  }
  const appEntries = topNames.filter(
    name => name !== 'python' && name !== 'node' && name !== 'installed.json' && name !== '.verified.tar.gz',
  );
  await mkdir(outDir, { recursive: true });

  const baseResult = await createDeterministicTar({
    sourceDir: resolvedRuntime,
    outFile: path.join(outDir, 'runtime-base.dat'),
    includeEntries: ['python'],
  });
  const appResult = await createDeterministicTar({
    sourceDir: resolvedRuntime,
    outFile: path.join(outDir, 'app-payload.dat'),
    includeEntries: appEntries,
    priorityFor: msixAppPayloadBucket,
  });

  return {
    layers: [
      { archive: 'runtime-base.dat', compression: 'none', sha256: baseResult.sha256 },
      { archive: 'app-payload.dat', compression: 'none', sha256: appResult.sha256 },
    ],
    stats: { base: baseResult, app: appResult },
  };
}
