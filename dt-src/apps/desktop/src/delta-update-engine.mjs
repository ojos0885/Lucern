/**
 * Lucern Desktop Delta Update Engine (Pure Node ESM, zero native dependencies).
 *
 * Implements a Velopack/bsdiff-inspired deterministic binary delta manifest,
 * copy/insert patch encoder & applier, full SHA-256 verification, and atomic
 * verify-before-switch staging with automatic fallback to the full release
 * package without ever mutating the active runtime directory.
 */

import { createHash, randomUUID, verify } from 'node:crypto';
import { createReadStream, realpathSync } from 'node:fs';
import {
  copyFile,
  mkdir,
  readFile,
  rename,
  rm,
  rmdir,
  stat,
  writeFile,
} from 'node:fs/promises';
import path from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import {
  DEFAULT_RANGE_CONCURRENCY,
  RangeDownloadError,
  downloadFileWithRange,
  planRangeChunks,
  probeRangeSupport,
} from './range-downloader.mjs';

export {
  DEFAULT_RANGE_CONCURRENCY,
  RangeDownloadError,
  downloadFileWithRange,
  planRangeChunks,
  probeRangeSupport,
};

export const DELTA_FORMAT_VERSION = 1;
export const DELTA_ALGORITHM = 'lucern-delta-v1';
export const DELTA_PATCH_MAGIC = Buffer.from('LDLT01', 'ascii');
export const OP_COPY = 0x01;
export const OP_INSERT = 0x02;

const HEX64_RE = /^[a-f0-9]{64}$/;
const UINT32_MAX = 0xffffffff;
const DEFAULT_BLOCK_SIZE = 48;
const DEFAULT_MIN_MATCH = 20;
const DEFAULT_MAX_CHAIN = 16;
const DEFAULT_MAX_OUTPUT_BYTES = 512 * 1024 * 1024;
const DEFAULT_MAX_PATCH_BYTES = 256 * 1024 * 1024;
const DEFAULT_MAX_OPS = 2_000_000;
const PREFIX_FILTER_MASK = (1 << 20) - 1;

export class DeltaUpdateError extends Error {
  constructor(code, message, cause) {
    super(message, cause ? { cause } : undefined);
    this.name = 'DeltaUpdateError';
    this.code = code;
  }
}

export function sha256Buffer(data) {
  const buf = Buffer.isBuffer(data) ? data : Buffer.from(data);
  return createHash('sha256').update(buf).digest('hex');
}

export async function sha256File(filePath) {
  return new Promise((resolve, reject) => {
    const hash = createHash('sha256');
    const stream = createReadStream(filePath);
    stream.on('data', chunk => hash.update(chunk));
    stream.on('error', reject);
    stream.on('end', () => resolve(hash.digest('hex')));
  });
}

function isNonNegativeSafeInt(value) {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && Number.isSafeInteger(value);
}

function isPositiveSafeInt(value) {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 && Number.isSafeInteger(value);
}

function isUInt32(value) {
  return isNonNegativeSafeInt(value) && value <= UINT32_MAX;
}

function resolveRealPathWithAncestors(filePath) {
  const abs = path.resolve(filePath);
  const tail = [];
  let cursor = abs;
  while (true) {
    try {
      const realBase = realpathSync(cursor);
      return tail.length ? path.join(realBase, ...tail.reverse()) : realBase;
    } catch {
      const parent = path.dirname(cursor);
      if (parent === cursor) {
        return abs;
      }
      tail.push(path.basename(cursor));
      cursor = parent;
    }
  }
}

function normalizePathForCompare(filePath) {
  const resolved = resolveRealPathWithAncestors(filePath);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

function isPathInsideOrEqual(candidatePath, protectedDir) {
  const normCandidate = normalizePathForCompare(candidatePath);
  const normDir = normalizePathForCompare(protectedDir);
  if (normCandidate === normDir) return true;
  const rel = path.relative(normDir, normCandidate);
  if (rel === '' || rel === '..' || path.isAbsolute(rel)) return false;
  if (rel.startsWith(`..${path.sep}`) || rel.startsWith('../')) return false;
  return true;
}

function toInsertBuffer(rawData) {
  if (Buffer.isBuffer(rawData)) return rawData;
  if (rawData instanceof Uint8Array) return Buffer.from(rawData);
  if (typeof rawData === 'string') return Buffer.from(rawData, 'utf8');
  if (Array.isArray(rawData) && rawData.every(n => typeof n === 'number' && Number.isInteger(n) && n >= 0 && n <= 255)) {
    return Buffer.from(rawData);
  }
  throw new DeltaUpdateError('patch_corrupt', 'Insert operation data must be a Buffer, Uint8Array, string, or byte array');
}

function assertHex64(value, fieldName) {
  if (typeof value !== 'string' || !HEX64_RE.test(value)) {
    throw new DeltaUpdateError('manifest_invalid', `Invalid SHA-256 hex digest for ${fieldName}`);
  }
  return value;
}

function freezeDeep(value) {
  if (value && typeof value === 'object') {
    for (const child of Object.values(value)) freezeDeep(child);
    Object.freeze(value);
  }
  return value;
}

/**
 * Velopack/bsdiff-style Delta Release Manifest model.
 */
export class DeltaReleaseManifest {
  constructor(raw) {
    const normalized = validateDeltaManifest(raw);
    Object.assign(this, normalized);
    Object.freeze(this);
  }

  toJSON() {
    return {
      formatVersion: this.formatVersion,
      algorithm: this.algorithm,
      baseVersion: this.baseVersion,
      targetVersion: this.targetVersion,
      baseSha256: this.baseSha256,
      targetSha256: this.targetSha256,
      baseSize: this.baseSize,
      targetSize: this.targetSize,
      patches: this.patches.map(p => ({ ...p })),
      fullPackage: { ...this.fullPackage },
      ...(this.createdAt ? { createdAt: this.createdAt } : {}),
      ...(this.signature ? { signature: this.signature } : {}),
    };
  }
}

function canonicalizeValue(value) {
  if (Array.isArray(value)) {
    return value.map(item => canonicalizeValue(item));
  }
  if (value && typeof value === 'object') {
    const sortedEntries = Object.entries(value)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([k, v]) => [k, canonicalizeValue(v)]);
    return Object.fromEntries(sortedEntries);
  }
  return value;
}

export function canonicalDeltaManifest(manifest) {
  const plain = typeof manifest?.toJSON === 'function' ? manifest.toJSON() : { ...manifest };
  delete plain.signature;
  return JSON.stringify(canonicalizeValue(plain));
}

export function validateDeltaManifest(raw) {
  if (!raw || typeof raw !== 'object') {
    throw new DeltaUpdateError('manifest_invalid', 'Delta manifest must be an object');
  }
  const formatVersion = raw.formatVersion ?? DELTA_FORMAT_VERSION;
  if (formatVersion !== DELTA_FORMAT_VERSION) {
    throw new DeltaUpdateError('manifest_invalid', `Unsupported delta manifest formatVersion: ${formatVersion}`);
  }
  const algorithm = raw.algorithm ?? DELTA_ALGORITHM;
  if (algorithm !== DELTA_ALGORITHM) {
    throw new DeltaUpdateError('manifest_invalid', `Unsupported delta algorithm: ${algorithm}`);
  }
  if (typeof raw.baseVersion !== 'string' || !raw.baseVersion.trim()) {
    throw new DeltaUpdateError('manifest_invalid', 'baseVersion is required');
  }
  if (typeof raw.targetVersion !== 'string' || !raw.targetVersion.trim()) {
    throw new DeltaUpdateError('manifest_invalid', 'targetVersion is required');
  }
  const baseSha256 = assertHex64(raw.baseSha256, 'baseSha256');
  const targetSha256 = assertHex64(raw.targetSha256, 'targetSha256');
  if (!isUInt32(raw.baseSize)) {
    throw new DeltaUpdateError('manifest_invalid', 'baseSize must be a uint32 non-negative integer');
  }
  if (!isUInt32(raw.targetSize)) {
    throw new DeltaUpdateError('manifest_invalid', 'targetSize must be a uint32 non-negative integer');
  }
  if (!Array.isArray(raw.patches) || raw.patches.length === 0) {
    throw new DeltaUpdateError('manifest_invalid', 'patches must be a non-empty array');
  }
  const seenIndices = new Set();
  let declaredEncoding = null;
  const patches = raw.patches.map((chunk, idx) => {
    if (!chunk || typeof chunk !== 'object') {
      throw new DeltaUpdateError('manifest_invalid', `Patch entry #${idx} must be an object`);
    }
    const encoding = chunk.encoding ?? 'gzip';
    if (encoding !== 'gzip' && encoding !== 'raw') {
      throw new DeltaUpdateError('manifest_invalid', `Unsupported patch encoding: ${encoding}`);
    }
    if (declaredEncoding === null) {
      declaredEncoding = encoding;
    } else if (declaredEncoding !== encoding) {
      throw new DeltaUpdateError('manifest_invalid', `Mixed patch encodings are not supported (${declaredEncoding} vs ${encoding})`);
    }
    if (!isPositiveSafeInt(chunk.compressedSize)) {
      throw new DeltaUpdateError('manifest_invalid', `Patch #${idx} compressedSize must be positive`);
    }
    if (chunk.uncompressedSize !== undefined && !isNonNegativeSafeInt(chunk.uncompressedSize)) {
      throw new DeltaUpdateError('manifest_invalid', `Patch #${idx} uncompressedSize must be non-negative`);
    }
    const chunkIndex = chunk.index !== undefined ? chunk.index : idx;
    if (!isNonNegativeSafeInt(chunkIndex)) {
      throw new DeltaUpdateError('manifest_invalid', `Patch #${idx} index must be a non-negative integer`);
    }
    if (seenIndices.has(chunkIndex)) {
      throw new DeltaUpdateError('manifest_invalid', `Duplicate patch chunk index: ${chunkIndex}`);
    }
    seenIndices.add(chunkIndex);
    return {
      id: typeof chunk.id === 'string' && chunk.id.trim() ? chunk.id.trim() : `chunk-${idx}`,
      index: chunkIndex,
      sha256: assertHex64(chunk.sha256, `patches[${idx}].sha256`),
      compressedSize: chunk.compressedSize,
      uncompressedSize: chunk.uncompressedSize ?? chunk.compressedSize,
      encoding,
      ...(typeof chunk.url === 'string' && chunk.url ? { url: chunk.url } : {}),
    };
  });

  if (!raw.fullPackage || typeof raw.fullPackage !== 'object') {
    throw new DeltaUpdateError('manifest_invalid', 'fullPackage fallback metadata is required');
  }
  const fullSha = assertHex64(raw.fullPackage.sha256, 'fullPackage.sha256');
  if (raw.fullPackage.size !== undefined && !isNonNegativeSafeInt(raw.fullPackage.size)) {
    throw new DeltaUpdateError('manifest_invalid', 'fullPackage.size must be a non-negative integer');
  }
  const fullPackage = {
    sha256: fullSha,
    size: raw.fullPackage.size ?? raw.targetSize,
    ...(typeof raw.fullPackage.url === 'string' && raw.fullPackage.url ? { url: raw.fullPackage.url } : {}),
    ...(typeof raw.fullPackage.filename === 'string' && raw.fullPackage.filename
      ? { filename: raw.fullPackage.filename }
      : {}),
  };

  return freezeDeep({
    formatVersion,
    algorithm,
    baseVersion: raw.baseVersion.trim(),
    targetVersion: raw.targetVersion.trim(),
    baseSha256,
    targetSha256,
    baseSize: raw.baseSize,
    targetSize: raw.targetSize,
    patches,
    fullPackage,
    ...(typeof raw.createdAt === 'string' && raw.createdAt ? { createdAt: raw.createdAt } : {}),
    ...(typeof raw.signature === 'string' && raw.signature ? { signature: raw.signature } : {}),
  });
}

export function verifyDeltaManifestSignature(manifest, publicKey) {
  if (!publicKey) return true;
  if (!manifest?.signature || typeof manifest.signature !== 'string') {
    throw new DeltaUpdateError('signature_invalid', 'Delta manifest signature is missing');
  }
  let ok = false;
  try {
    ok = verify(
      null,
      Buffer.from(canonicalDeltaManifest(manifest)),
      publicKey,
      Buffer.from(manifest.signature, 'base64'),
    );
  } catch (error) {
    throw new DeltaUpdateError('signature_invalid', `Delta manifest signature verification failed: ${error.message}`, error);
  }
  if (!ok) {
    throw new DeltaUpdateError('signature_invalid', 'Delta manifest signature verification failed');
  }
  return true;
}

/**
 * Helper to create a validated DeltaReleaseManifest from a created patch.
 */
export function createDeltaManifest({
  baseVersion,
  targetVersion,
  patchResult,
  patchUrl = '',
  fullPackageUrl = '',
  fullPackageFilename = '',
  fullPackageSha256,
  fullPackageSize,
  chunkSize = 0,
  createdAt = new Date().toISOString(),
  signature,
}) {
  if (!patchResult || !Buffer.isBuffer(patchResult.compressed)) {
    throw new DeltaUpdateError('manifest_invalid', 'patchResult with compressed Buffer is required');
  }
  if (chunkSize !== 0 && !isPositiveSafeInt(chunkSize)) {
    throw new DeltaUpdateError('manifest_invalid', 'chunkSize must be 0 or a positive safe integer');
  }
  const payload = patchResult.compressed;
  const patches = [];
  if (chunkSize > 0 && payload.length > chunkSize) {
    let idx = 0;
    for (let offset = 0; offset < payload.length; offset += chunkSize) {
      const slice = payload.subarray(offset, Math.min(payload.length, offset + chunkSize));
      patches.push({
        id: `delta-${baseVersion}-to-${targetVersion}-part-${idx}`,
        index: idx,
        sha256: sha256Buffer(slice),
        compressedSize: slice.length,
        uncompressedSize: idx === 0 ? patchResult.uncompressedSize : 0,
        encoding: 'gzip',
        ...(patchUrl ? { url: `${patchUrl}.part${idx}` } : {}),
      });
      idx += 1;
    }
  } else {
    patches.push({
      id: `delta-${baseVersion}-to-${targetVersion}`,
      index: 0,
      sha256: patchResult.patchSha256,
      compressedSize: payload.length,
      uncompressedSize: patchResult.uncompressedSize,
      encoding: 'gzip',
      ...(patchUrl ? { url: patchUrl } : {}),
    });
  }

  return new DeltaReleaseManifest({
    formatVersion: DELTA_FORMAT_VERSION,
    algorithm: DELTA_ALGORITHM,
    baseVersion,
    targetVersion,
    baseSha256: patchResult.baseSha256,
    targetSha256: patchResult.targetSha256,
    baseSize: patchResult.baseSize,
    targetSize: patchResult.targetSize,
    patches,
    fullPackage: {
      sha256: fullPackageSha256 ?? patchResult.targetSha256,
      size: fullPackageSize ?? patchResult.targetSize,
      ...(fullPackageUrl ? { url: fullPackageUrl } : {}),
      ...(fullPackageFilename ? { filename: fullPackageFilename } : {}),
    },
    createdAt,
    ...(signature ? { signature } : {}),
  });
}

function fingerprintKey(buf, offset, width) {
  // Fast deterministic key over 16 bytes (two BigUInt64 words serialized as hex-ish string)
  const w = Math.min(width, buf.length - offset);
  return buf.subarray(offset, offset + w).toString('latin1');
}

function prefixHash4(buf, offset) {
  return (Math.imul(buf.readUInt32BE(offset), 2654435761) >>> 12) & PREFIX_FILTER_MASK;
}

function buildBaseIndex(base, keyWidth, step, maxChain) {
  const index = new Map();
  const usePrefixFilter = base.length > 4 * 1024 * 1024 && keyWidth >= 4;
  const prefixFilter = usePrefixFilter ? new Uint8Array(PREFIX_FILTER_MASK + 1) : null;
  if (base.length < keyWidth) return { index, prefixFilter };
  for (let off = 0; off + keyWidth <= base.length; off += step) {
    if (prefixFilter) prefixFilter[prefixHash4(base, off)] = 1;
    const key = fingerprintKey(base, off, keyWidth);
    let bucket = index.get(key);
    if (!bucket) {
      bucket = [off];
      index.set(key, bucket);
    } else if (bucket.length < maxChain) {
      bucket.push(off);
    }
  }
  return { index, prefixFilter };
}

/**
 * Encode deterministic copy/insert operations into binary LDLT01 format.
 */
export function serializeDeltaPatch(ops, { baseSize, targetSize }) {
  if (!Array.isArray(ops)) {
    throw new DeltaUpdateError('patch_corrupt', 'ops must be an array');
  }
  if (!isUInt32(baseSize) || !isUInt32(targetSize)) {
    throw new DeltaUpdateError('patch_corrupt', 'baseSize and targetSize must be uint32 non-negative integers');
  }
  if (ops.length > UINT32_MAX) {
    throw new DeltaUpdateError('patch_corrupt', 'Too many delta ops to encode in LDLT01');
  }

  const parts = [];
  const header = Buffer.alloc(DELTA_PATCH_MAGIC.length + 12);
  DELTA_PATCH_MAGIC.copy(header, 0);
  header.writeUInt32BE(baseSize, 6);
  header.writeUInt32BE(targetSize, 10);
  header.writeUInt32BE(ops.length, 14);
  parts.push(header);

  for (const item of ops) {
    if (item.op === 'copy') {
      if (!isUInt32(item.offset) || !isPositiveSafeInt(item.length) || item.length > UINT32_MAX) {
        throw new DeltaUpdateError('patch_corrupt', 'Invalid copy operation bounds');
      }
      const rec = Buffer.alloc(9);
      rec.writeUInt8(OP_COPY, 0);
      rec.writeUInt32BE(item.offset, 1);
      rec.writeUInt32BE(item.length, 5);
      parts.push(rec);
    } else if (item.op === 'insert') {
      const data = toInsertBuffer(item.data ?? []);
      if (data.length === 0 || data.length > UINT32_MAX) {
        throw new DeltaUpdateError('patch_corrupt', 'Insert operation must have non-empty uint32 data');
      }
      const rec = Buffer.alloc(5);
      rec.writeUInt8(OP_INSERT, 0);
      rec.writeUInt32BE(data.length, 1);
      parts.push(rec, data);
    } else {
      throw new DeltaUpdateError('patch_corrupt', `Unknown delta op: ${String(item?.op)}`);
    }
  }

  return Buffer.concat(parts);
}

/**
 * Decode a raw or gzip-compressed LDLT01 patch buffer with strict bounds checks.
 */
export function deserializeDeltaPatch(
  patchBuffer,
  { maxPatchBytes = DEFAULT_MAX_PATCH_BYTES, maxOps = DEFAULT_MAX_OPS, expectedEncoding = null } = {},
) {
  if (!Buffer.isBuffer(patchBuffer) && !(patchBuffer instanceof Uint8Array)) {
    throw new DeltaUpdateError('patch_corrupt', 'Patch payload must be a Buffer or Uint8Array');
  }
  let raw = Buffer.isBuffer(patchBuffer) ? patchBuffer : Buffer.from(patchBuffer);
  if (raw.length === 0) {
    throw new DeltaUpdateError('patch_corrupt', 'Patch payload is empty');
  }

  const isGzipMagic = raw.length >= 2 && raw[0] === 0x1f && raw[1] === 0x8b;
  if (expectedEncoding === 'gzip' && !isGzipMagic) {
    throw new DeltaUpdateError('patch_corrupt', 'Expected gzip-encoded delta patch');
  }
  if (expectedEncoding === 'raw' && isGzipMagic) {
    throw new DeltaUpdateError('patch_corrupt', 'Unexpected gzip header for raw-encoded delta patch');
  }

  // Detect gzip magic (0x1f 0x8b) and decompress with hard upper cap against zip bombs.
  if (isGzipMagic) {
    try {
      raw = gunzipSync(raw, { maxOutputLength: maxPatchBytes });
    } catch (error) {
      throw new DeltaUpdateError('patch_corrupt', `Failed to decompress delta patch: ${error.message}`, error);
    }
  }

  if (raw.length > maxPatchBytes) {
    throw new DeltaUpdateError('patch_corrupt', `Patch exceeds maxPatchBytes (${maxPatchBytes})`);
  }
  const headerLen = DELTA_PATCH_MAGIC.length + 12;
  if (raw.length < headerLen) {
    throw new DeltaUpdateError('patch_corrupt', 'Delta patch header is truncated');
  }
  if (!raw.subarray(0, DELTA_PATCH_MAGIC.length).equals(DELTA_PATCH_MAGIC)) {
    throw new DeltaUpdateError('patch_corrupt', 'Invalid delta patch magic header');
  }

  const baseSize = raw.readUInt32BE(6);
  const targetSize = raw.readUInt32BE(10);
  const opCount = raw.readUInt32BE(14);
  const maxPossibleOps = Math.floor((raw.length - headerLen) / 6);
  if (opCount > maxOps || opCount > maxPossibleOps) {
    throw new DeltaUpdateError(
      'patch_corrupt',
      `Declared opCount (${opCount}) exceeds safe bounds (maxOps=${maxOps}, payloadMax=${maxPossibleOps})`,
    );
  }
  const ops = [];
  let cursor = headerLen;

  for (let i = 0; i < opCount; i += 1) {
    if (cursor >= raw.length) {
      throw new DeltaUpdateError('patch_corrupt', `Truncated delta op stream at op #${i}`);
    }
    const tag = raw.readUInt8(cursor);
    cursor += 1;
    if (tag === OP_COPY) {
      if (cursor + 8 > raw.length) {
        throw new DeltaUpdateError('patch_corrupt', `Truncated copy op at op #${i}`);
      }
      const offset = raw.readUInt32BE(cursor);
      const length = raw.readUInt32BE(cursor + 4);
      cursor += 8;
      if (length === 0) {
        throw new DeltaUpdateError('patch_corrupt', `Zero-length copy op at op #${i}`);
      }
      ops.push({ op: 'copy', offset, length });
    } else if (tag === OP_INSERT) {
      if (cursor + 4 > raw.length) {
        throw new DeltaUpdateError('patch_corrupt', `Truncated insert length at op #${i}`);
      }
      const length = raw.readUInt32BE(cursor);
      cursor += 4;
      if (length === 0) {
        throw new DeltaUpdateError('patch_corrupt', `Zero-length insert op at op #${i}`);
      }
      if (cursor + length > raw.length) {
        throw new DeltaUpdateError('patch_corrupt', `Truncated insert data at op #${i}`);
      }
      const data = Buffer.from(raw.subarray(cursor, cursor + length));
      cursor += length;
      ops.push({ op: 'insert', data });
    } else {
      throw new DeltaUpdateError('patch_corrupt', `Unknown delta op tag 0x${tag.toString(16)} at op #${i}`);
    }
  }

  if (cursor !== raw.length) {
    throw new DeltaUpdateError('patch_corrupt', `Unexpected ${raw.length - cursor} trailing bytes in delta patch`);
  }

  return { baseSize, targetSize, ops };
}

function safeIntOption(value, fallback, min, max) {
  const num = typeof value === 'number' && Number.isFinite(value) ? Math.trunc(value) : fallback;
  return Math.max(min, Math.min(max, num));
}

/**
 * Deterministically generate a copy/insert binary delta patch from baseBuffer -> targetBuffer.
 */
export function createDeltaPatch(baseInput, targetInput, options = {}) {
  const base = Buffer.isBuffer(baseInput) ? baseInput : Buffer.from(baseInput);
  const target = Buffer.isBuffer(targetInput) ? targetInput : Buffer.from(targetInput);
  const keyWidth = safeIntOption(options.keyWidth, 16, 8, 32);
  const minMatch = safeIntOption(options.minMatch, DEFAULT_MIN_MATCH, keyWidth, 1024);
  const defaultBlock =
    base.length > 32 * 1024 * 1024
      ? 512
      : base.length > 4 * 1024 * 1024
        ? 128
        : DEFAULT_BLOCK_SIZE;
  const blockStep = safeIntOption(options.blockSize, defaultBlock, 8, 65536);
  const maxChain = safeIntOption(options.maxChain, DEFAULT_MAX_CHAIN, 1, 256);

  const { index, prefixFilter } = buildBaseIndex(base, keyWidth, blockStep, maxChain);
  const ops = [];
  let pendingStart = 0;
  let pos = 0;

  const pushCopy = (offset, length) => {
    const prev = ops[ops.length - 1];
    if (prev && prev.op === 'copy' && prev.offset + prev.length === offset) {
      prev.length += length;
    } else {
      ops.push({ op: 'copy', offset, length });
    }
  };

  const pushInsert = slice => {
    if (slice.length === 0) return;
    const prev = ops[ops.length - 1];
    if (prev && prev.op === 'insert') {
      prev.data = Buffer.concat([prev.data, slice]);
    } else {
      ops.push({ op: 'insert', data: Buffer.from(slice) });
    }
  };

  while (pos + keyWidth <= target.length) {
    if (prefixFilter && prefixFilter[prefixHash4(target, pos)] === 0) {
      pos += 1;
      continue;
    }
    const key = fingerprintKey(target, pos, keyWidth);
    const candidates = index.get(key);
    let bestBaseOff = -1;
    let bestTargetStart = pos;
    let bestLen = 0;

    if (candidates) {
      for (const candOff of candidates) {
        // Extend backwards into pending insert range for tighter diffs
        let back = 0;
        const maxBack = Math.min(candOff, pos - pendingStart);
        while (back < maxBack && base[candOff - back - 1] === target[pos - back - 1]) {
          back += 1;
        }
        const matchBaseStart = candOff - back;
        const matchTargetStart = pos - back;

        // Extend forward greedily
        let fwd = keyWidth;
        const maxFwd = Math.min(base.length - candOff, target.length - pos);
        while (fwd < maxFwd && base[candOff + fwd] === target[pos + fwd]) {
          fwd += 1;
        }
        const totalLen = back + fwd;
        if (totalLen >= minMatch && totalLen > bestLen) {
          bestLen = totalLen;
          bestBaseOff = matchBaseStart;
          bestTargetStart = matchTargetStart;
        }
      }
    }

    if (bestLen >= minMatch) {
      if (bestTargetStart > pendingStart) {
        pushInsert(target.subarray(pendingStart, bestTargetStart));
      }
      pushCopy(bestBaseOff, bestLen);
      pos = bestTargetStart + bestLen;
      pendingStart = pos;
    } else {
      pos += 1;
    }
  }

  if (pendingStart < target.length) {
    pushInsert(target.subarray(pendingStart));
  }

  const serialized = serializeDeltaPatch(ops, {
    baseSize: base.length,
    targetSize: target.length,
  });
  const defaultLevel = serialized.length > 1024 * 1024 ? 6 : 9;
  const compressionLevel = safeIntOption(options.compressionLevel, defaultLevel, 1, 9);
  const compressed = gzipSync(serialized, { level: compressionLevel });
  const copyBytes = ops.reduce((sum, op) => sum + (op.op === 'copy' ? op.length : 0), 0);
  const insertBytes = ops.reduce((sum, op) => sum + (op.op === 'insert' ? op.data.length : 0), 0);

  return {
    ops,
    serialized,
    compressed,
    baseSha256: sha256Buffer(base),
    targetSha256: sha256Buffer(target),
    patchSha256: sha256Buffer(compressed),
    baseSize: base.length,
    targetSize: target.length,
    uncompressedSize: serialized.length,
    compressedSize: compressed.length,
    stats: {
      opCount: ops.length,
      copyBytes,
      insertBytes,
      savingsRatio: target.length > 0 ? Number((1 - compressed.length / target.length).toFixed(4)) : 0,
    },
  };
}

/**
 * Pure deterministic copy/insert delta patch applier with full bounds and SHA-256 checks.
 */
export function applyDeltaPatch(baseInput, patchOrOps, options = {}) {
  const base = Buffer.isBuffer(baseInput) ? baseInput : Buffer.from(baseInput);
  const maxOutputBytes = options.maxOutputBytes ?? DEFAULT_MAX_OUTPUT_BYTES;

  if (options.expectedBaseSha256) {
    const actualBaseSha = sha256Buffer(base);
    if (actualBaseSha !== options.expectedBaseSha256) {
      throw new DeltaUpdateError(
        'base_sha256_mismatch',
        `Base artifact SHA-256 mismatch: expected ${options.expectedBaseSha256}, got ${actualBaseSha}`,
      );
    }
  }

  let ops;
  let declaredBaseSize = null;
  let declaredTargetSize = null;

  if (Buffer.isBuffer(patchOrOps) || patchOrOps instanceof Uint8Array) {
    const parsed = deserializeDeltaPatch(patchOrOps, {
      maxPatchBytes: options.maxPatchBytes ?? DEFAULT_MAX_PATCH_BYTES,
      maxOps: options.maxOps ?? DEFAULT_MAX_OPS,
      expectedEncoding: options.expectedEncoding ?? null,
    });
    ops = parsed.ops;
    declaredBaseSize = parsed.baseSize;
    declaredTargetSize = parsed.targetSize;
  } else if (Array.isArray(patchOrOps)) {
    ops = patchOrOps;
  } else if (patchOrOps && Array.isArray(patchOrOps.ops)) {
    ops = patchOrOps.ops;
    declaredBaseSize = patchOrOps.baseSize ?? null;
    declaredTargetSize = patchOrOps.targetSize ?? null;
  } else {
    throw new DeltaUpdateError('patch_corrupt', 'Unsupported patch format passed to applyDeltaPatch');
  }

  if (declaredBaseSize !== null && declaredBaseSize !== base.length) {
    throw new DeltaUpdateError(
      'base_size_mismatch',
      `Base size mismatch: patch expects ${declaredBaseSize} bytes, got ${base.length}`,
    );
  }
  if (declaredTargetSize !== null && declaredTargetSize > maxOutputBytes) {
    throw new DeltaUpdateError(
      'patch_corrupt',
      `Declared target size (${declaredTargetSize}) exceeds maxOutputBytes (${maxOutputBytes})`,
    );
  }

  const chunks = [];
  let outputLength = 0;

  for (let i = 0; i < ops.length; i += 1) {
    const item = ops[i];
    if (!item || typeof item !== 'object') {
      throw new DeltaUpdateError('patch_corrupt', `Malformed op at index ${i}`);
    }
    if (item.op === 'copy') {
      if (!isNonNegativeSafeInt(item.offset) || !isPositiveSafeInt(item.length)) {
        throw new DeltaUpdateError('patch_corrupt', `Invalid copy bounds at op #${i}`);
      }
      if (item.offset + item.length > base.length) {
        throw new DeltaUpdateError(
          'patch_corrupt',
          `Copy op #${i} out of bounds (${item.offset}+${item.length} > ${base.length})`,
        );
      }
      outputLength += item.length;
      if (outputLength > maxOutputBytes) {
        throw new DeltaUpdateError('patch_corrupt', `Reconstructed output exceeds maxOutputBytes (${maxOutputBytes})`);
      }
      chunks.push(base.subarray(item.offset, item.offset + item.length));
    } else if (item.op === 'insert') {
      const data = toInsertBuffer(item.data ?? []);
      outputLength += data.length;
      if (outputLength > maxOutputBytes) {
        throw new DeltaUpdateError('patch_corrupt', `Reconstructed output exceeds maxOutputBytes (${maxOutputBytes})`);
      }
      chunks.push(data);
    } else {
      throw new DeltaUpdateError('patch_corrupt', `Unknown delta op at index ${i}: ${String(item.op)}`);
    }
  }

  if (declaredTargetSize !== null && outputLength !== declaredTargetSize) {
    throw new DeltaUpdateError(
      'target_size_mismatch',
      `Reconstructed size (${outputLength}) does not match declared targetSize (${declaredTargetSize})`,
    );
  }

  const output = Buffer.concat(chunks, outputLength);

  if (options.expectedTargetSha256) {
    const actualTargetSha = sha256Buffer(output);
    if (actualTargetSha !== options.expectedTargetSha256) {
      throw new DeltaUpdateError(
        'target_sha256_mismatch',
        `Target artifact SHA-256 mismatch: expected ${options.expectedTargetSha256}, got ${actualTargetSha}`,
      );
    }
  }

  return output;
}

async function materializeToFile(payloadOrPath, destPath) {
  if (typeof payloadOrPath === 'string') {
    await copyFile(payloadOrPath, destPath);
    return;
  }
  if (Buffer.isBuffer(payloadOrPath) || payloadOrPath instanceof Uint8Array) {
    await writeFile(destPath, payloadOrPath);
    return;
  }
  throw new DeltaUpdateError('full_package_invalid', 'fullPackageProvider must return a Buffer, Uint8Array, or file path');
}

async function atomicPublishFile(stagedFile, targetFilePath) {
  await mkdir(path.dirname(targetFilePath), { recursive: true });
  try {
    await rename(stagedFile, targetFilePath);
  } catch (error) {
    if (error.code === 'EXDEV') {
      const siblingTmp = `${targetFilePath}.staging-${randomUUID()}`;
      try {
        await copyFile(stagedFile, siblingTmp);
        await rename(siblingTmp, targetFilePath);
      } catch (copyError) {
        await rm(siblingTmp, { force: true }).catch(() => {});
        throw copyError;
      }
      await rm(stagedFile, { force: true }).catch(() => {});
      return;
    }
    throw error;
  }
}

/**
 * Create a `patchProvider` backed by 4–6 thread HTTP Range concurrent download with
 * persistent on-disk chunk resume and SHA-256 verification.
 */
export function createRangePatchProvider(options = {}) {
  const {
    workDir,
    resumeDir = '',
    concurrency = DEFAULT_RANGE_CONCURRENCY,
    minChunkBytes,
    maxChunkBytes,
    minRangeFileSize,
    resume = true,
    fallbackToSingleStream = true,
    headers,
    timeoutMs,
    maxRedirects,
    maxChunkRetries,
    maxSingleRetries,
    retryDelayMs,
    allowedHosts,
    allowHttp = true,
    signal,
    onProgress,
  } = options;

  return async (chunkMeta, idx) => {
    if (!chunkMeta?.url) {
      throw new DeltaUpdateError('patch_unavailable', `Patch chunk #${idx} has no download URL`);
    }
    const cleanResumeDir = typeof resumeDir === 'string' ? resumeDir.trim() : '';
    const baseDir = cleanResumeDir || workDir;
    if (!baseDir) {
      throw new DeltaUpdateError('invalid_arguments', 'workDir or resumeDir is required for createRangePatchProvider');
    }
    await mkdir(baseDir, { recursive: true });
    const safeId = String(chunkMeta.id || `chunk-${chunkMeta.index ?? idx}`).replace(/[^a-zA-Z0-9._-]/g, '_');
    const destPath = path.join(baseDir, `${safeId}.delta`);
    try {
      const result = await downloadFileWithRange({
        url: chunkMeta.url,
        destPath,
        expectedSha256: chunkMeta.sha256,
        expectedSize: chunkMeta.compressedSize,
        concurrency,
        minChunkBytes,
        maxChunkBytes,
        minRangeFileSize,
        resume,
        fallbackToSingleStream,
        headers,
        timeoutMs,
        maxRedirects,
        maxChunkRetries,
        maxSingleRetries,
        retryDelayMs,
        allowedHosts,
        allowHttp,
        signal,
        onProgress: onProgress
          ? progress => onProgress({ ...progress, phase: 'patch', chunkId: chunkMeta.id, chunkIndex: chunkMeta.index ?? idx })
          : null,
      });
      return result.destPath;
    } catch (error) {
      if (error instanceof RangeDownloadError) {
        if (error.code === 'sha256_mismatch') {
          throw new DeltaUpdateError('patch_sha256_mismatch', error.message, error);
        }
        if (error.code === 'size_mismatch') {
          throw new DeltaUpdateError('patch_size_mismatch', error.message, error);
        }
      }
      throw error;
    }
  };
}

/**
 * Create a `fullPackageProvider` backed by 4–6 thread HTTP Range concurrent download
 * with persistent on-disk resume and SHA-256 verification.
 */
export function createRangeFullPackageProvider(options = {}) {
  const {
    workDir,
    resumeDir = '',
    concurrency = DEFAULT_RANGE_CONCURRENCY,
    minChunkBytes,
    maxChunkBytes,
    minRangeFileSize,
    resume = true,
    fallbackToSingleStream = true,
    headers,
    timeoutMs,
    maxRedirects,
    maxChunkRetries,
    maxSingleRetries,
    retryDelayMs,
    allowedHosts,
    allowHttp = true,
    signal,
    onProgress,
  } = options;

  return async fullPackageMeta => {
    if (!fullPackageMeta?.url) {
      throw new DeltaUpdateError('full_package_invalid', 'fullPackage.url is required for Range download');
    }
    const cleanResumeDir = typeof resumeDir === 'string' ? resumeDir.trim() : '';
    const baseDir = cleanResumeDir || workDir;
    if (!baseDir) {
      throw new DeltaUpdateError('invalid_arguments', 'workDir or resumeDir is required for createRangeFullPackageProvider');
    }
    await mkdir(baseDir, { recursive: true });
    const safeName = String(fullPackageMeta.filename || 'full-package.bin').replace(/[^a-zA-Z0-9._-]/g, '_');
    const destPath = path.join(baseDir, safeName);
    try {
      const result = await downloadFileWithRange({
        url: fullPackageMeta.url,
        destPath,
        expectedSha256: fullPackageMeta.sha256,
        expectedSize: fullPackageMeta.size,
        concurrency,
        minChunkBytes,
        maxChunkBytes,
        minRangeFileSize,
        resume,
        fallbackToSingleStream,
        headers,
        timeoutMs,
        maxRedirects,
        maxChunkRetries,
        maxSingleRetries,
        retryDelayMs,
        allowedHosts,
        allowHttp,
        signal,
        onProgress: onProgress
          ? progress => onProgress({ ...progress, phase: 'full_package' })
          : null,
      });
      return result.destPath;
    } catch (error) {
      if (error instanceof RangeDownloadError) {
        if (error.code === 'sha256_mismatch') {
          throw new DeltaUpdateError('full_package_sha256_mismatch', error.message, error);
        }
        if (error.code === 'size_mismatch') {
          throw new DeltaUpdateError('full_package_size_mismatch', error.message, error);
        }
      }
      throw error;
    }
  };
}

/**
 * Atomic verify-before-switch delta updater with automatic full-package fallback.
 *
 * Guarantees:
 * 1. Never mutates `currentRuntimeDir` or `baseFilePath` in place.
 * 2. Verifies manifest schema, optional Ed25519 signature, base SHA-256, every
 *    patch chunk SHA-256, reconstructed target SHA-256, and on-disk staged SHA-256.
 * 3. On ANY delta verification failure, automatically falls back to `fullPackageProvider`,
 *    verifies the full package's SHA-256, and only publishes after verification succeeds.
 * 4. If both delta and full fallback fail, cleans staging and leaves existing files intact.
 */
export async function applyDeltaUpdateWithFallback({
  manifest: rawManifest,
  baseFilePath,
  currentRuntimeDir,
  targetFilePath,
  stageDir,
  patchProvider,
  fullPackageProvider,
  downloadOptions = null,
  publicKey = null,
  maxOutputBytes = DEFAULT_MAX_OUTPUT_BYTES,
  maxPatchBytes = DEFAULT_MAX_PATCH_BYTES,
}) {
  if (!targetFilePath || typeof targetFilePath !== 'string') {
    throw new DeltaUpdateError('invalid_arguments', 'targetFilePath is required');
  }
  if (currentRuntimeDir) {
    if (isPathInsideOrEqual(targetFilePath, currentRuntimeDir)) {
      throw new DeltaUpdateError(
        'runtime_protection_violation',
        'targetFilePath must not overwrite files inside the active currentRuntimeDir',
      );
    }
    if (stageDir && isPathInsideOrEqual(stageDir, currentRuntimeDir)) {
      throw new DeltaUpdateError(
        'runtime_protection_violation',
        'stageDir must not be placed inside the active currentRuntimeDir',
      );
    }
  }
  if (baseFilePath && typeof baseFilePath === 'string') {
    if (normalizePathForCompare(targetFilePath) === normalizePathForCompare(baseFilePath)) {
      throw new DeltaUpdateError(
        'runtime_protection_violation',
        'targetFilePath must not overwrite baseFilePath in place',
      );
    }
  }

  const stagingRoot = stageDir
    ? path.join(stageDir, `delta-stage-${randomUUID()}`)
    : path.join(path.dirname(targetFilePath), `.delta-stage-${randomUUID()}`);
  await mkdir(stagingRoot, { recursive: true });

  const internalCompletedFiles = new Set();
  const internalStateDirsToCleanOnPublish = new Set();
  const internalResumeDir =
    downloadOptions && typeof downloadOptions.resumeDir === 'string' && downloadOptions.resumeDir.trim()
      ? path.resolve(downloadOptions.resumeDir.trim())
      : '';
  const usesInternalPatchProvider = typeof patchProvider !== 'function' && Boolean(downloadOptions);
  const usesInternalFullProvider = typeof fullPackageProvider !== 'function' && Boolean(downloadOptions);
  let internalResumeDirTouched = false;
  let published = false;

  let manifest = null;
  let fallbackReason = '';
  let deltaErrorDetail = '';

  try {
    // 1. Validate manifest + optional signature before attempting delta.
    try {
      manifest = validateDeltaManifest(rawManifest);
      verifyDeltaManifestSignature(manifest, publicKey);
    } catch (error) {
      fallbackReason = error instanceof DeltaUpdateError ? error.code : 'manifest_invalid';
      deltaErrorDetail = error.message;
      // If manifest itself is invalid or signature invalid, refuse unsafe blind fallback unless
      // manifest was syntactically valid and caller only hit signature error -> fail closed!
      return {
        ok: false,
        mode: 'failed',
        fallbackUsed: false,
        fallbackReason,
        error: deltaErrorDetail,
        preservedCurrentRuntime: true,
      };
    }

    const patchWorkDir = path.join(stagingRoot, 'patch-downloads');
    const fullWorkDir = path.join(stagingRoot, 'full-downloads');
    if (usesInternalPatchProvider) {
      const patchBaseDir = internalResumeDir || patchWorkDir;
      for (let idx = 0; idx < manifest.patches.length; idx += 1) {
        const chunkMeta = manifest.patches[idx];
        const safeId = String(chunkMeta?.id || `chunk-${chunkMeta?.index ?? idx}`).replace(/[^a-zA-Z0-9._-]/g, '_');
        internalStateDirsToCleanOnPublish.add(`${path.resolve(path.join(patchBaseDir, `${safeId}.delta`))}.dlparts`);
      }
    }
    if (usesInternalFullProvider && manifest.fullPackage) {
      const fullBaseDir = internalResumeDir || fullWorkDir;
      const safeName = String(manifest.fullPackage.filename || 'full-package.bin').replace(/[^a-zA-Z0-9._-]/g, '_');
      internalStateDirsToCleanOnPublish.add(`${path.resolve(path.join(fullBaseDir, safeName))}.dlparts`);
    }

    const resolvedPatchProvider = usesInternalPatchProvider
      ? (() => {
          const inner = createRangePatchProvider({
            ...downloadOptions,
            resumeDir: internalResumeDir,
            workDir: patchWorkDir,
          });
          return async (chunkMeta, idx) => {
            if (internalResumeDir) internalResumeDirTouched = true;
            const downloadedPath = await inner(chunkMeta, idx);
            if (typeof downloadedPath === 'string' && downloadedPath) {
              internalCompletedFiles.add(downloadedPath);
            }
            return downloadedPath;
          };
        })()
      : typeof patchProvider === 'function'
        ? patchProvider
        : null;
    const resolvedFullProvider = usesInternalFullProvider
      ? (() => {
          const inner = createRangeFullPackageProvider({
            ...downloadOptions,
            resumeDir: internalResumeDir,
            workDir: fullWorkDir,
          });
          return async (fullPackageMeta, manifestObj, reason) => {
            if (internalResumeDir) internalResumeDirTouched = true;
            const downloadedPath = await inner(fullPackageMeta, manifestObj, reason);
            if (typeof downloadedPath === 'string' && downloadedPath) {
              internalCompletedFiles.add(downloadedPath);
            }
            return downloadedPath;
          };
        })()
      : typeof fullPackageProvider === 'function'
        ? fullPackageProvider
        : null;

    // 2. Attempt delta path inside isolated staging directory.
    try {
      if (typeof resolvedPatchProvider !== 'function') {
        throw new DeltaUpdateError('patch_unavailable', 'patchProvider is not configured');
      }
      if (!baseFilePath || typeof baseFilePath !== 'string') {
        throw new DeltaUpdateError('base_archive_missing', 'No local base archive path was provided for delta update');
      }
      let baseBuffer;
      try {
        baseBuffer = await readFile(baseFilePath);
      } catch (error) {
        if (error?.code === 'ENOENT' || error?.code === 'ENOTDIR') {
          throw new DeltaUpdateError('base_archive_missing', `Base archive not found at ${baseFilePath}`, error);
        }
        throw error;
      }
      const actualBaseSha = sha256Buffer(baseBuffer);
      if (actualBaseSha !== manifest.baseSha256) {
        throw new DeltaUpdateError(
          'base_sha256_mismatch',
          `Base file SHA-256 mismatch: expected ${manifest.baseSha256}, got ${actualBaseSha}`,
        );
      }

      const sortedPatches = [...manifest.patches].sort((a, b) => a.index - b.index);
      const declaredTotalCompressed = sortedPatches.reduce((acc, c) => acc + c.compressedSize, 0);
      if (declaredTotalCompressed > maxPatchBytes) {
        throw new DeltaUpdateError(
          'patch_size_mismatch',
          `Declared patch chunks total (${declaredTotalCompressed}) exceeds maxPatchBytes (${maxPatchBytes})`,
        );
      }
      const chunkBuffers = [];
      let totalReceivedBytes = 0;
      for (let idx = 0; idx < sortedPatches.length; idx += 1) {
        const chunkMeta = sortedPatches[idx];
        const rawChunk = await resolvedPatchProvider(chunkMeta, idx);
        const chunkBuf = Buffer.isBuffer(rawChunk)
          ? rawChunk
          : rawChunk instanceof Uint8Array
            ? Buffer.from(rawChunk)
            : typeof rawChunk === 'string'
              ? await readFile(rawChunk)
              : null;
        if (!chunkBuf) {
          throw new DeltaUpdateError('patch_corrupt', `Patch chunk ${chunkMeta.id} returned invalid payload`);
        }
        totalReceivedBytes += chunkBuf.length;
        if (totalReceivedBytes > maxPatchBytes) {
          throw new DeltaUpdateError(
            'patch_size_mismatch',
            `Received patch bytes (${totalReceivedBytes}) exceeds maxPatchBytes (${maxPatchBytes})`,
          );
        }
        const chunkSha = sha256Buffer(chunkBuf);
        if (chunkSha !== chunkMeta.sha256) {
          throw new DeltaUpdateError(
            'patch_sha256_mismatch',
            `Patch chunk ${chunkMeta.id} SHA-256 mismatch: expected ${chunkMeta.sha256}, got ${chunkSha}`,
          );
        }
        if (chunkBuf.length !== chunkMeta.compressedSize) {
          throw new DeltaUpdateError(
            'patch_size_mismatch',
            `Patch chunk ${chunkMeta.id} size mismatch: expected ${chunkMeta.compressedSize}, got ${chunkBuf.length}`,
          );
        }
        chunkBuffers.push(chunkBuf);
      }

      const assembledPatch = Buffer.concat(chunkBuffers);
      const reconstructed = applyDeltaPatch(baseBuffer, assembledPatch, {
        expectedBaseSha256: manifest.baseSha256,
        expectedTargetSha256: manifest.targetSha256,
        maxOutputBytes,
        maxPatchBytes,
        expectedEncoding: sortedPatches[0]?.encoding ?? null,
      });

      if (reconstructed.length !== manifest.targetSize) {
        throw new DeltaUpdateError(
          'target_size_mismatch',
          `Reconstructed target size ${reconstructed.length} != manifest targetSize ${manifest.targetSize}`,
        );
      }

      const stagedTarget = path.join(stagingRoot, 'delta-reconstructed.bin');
      await writeFile(stagedTarget, reconstructed);

      // Re-verify persisted bytes on disk before atomic publish
      const diskSha = await sha256File(stagedTarget);
      if (diskSha !== manifest.targetSha256) {
        throw new DeltaUpdateError(
          'staged_disk_sha256_mismatch',
          `Staged disk SHA-256 mismatch: expected ${manifest.targetSha256}, got ${diskSha}`,
        );
      }

      await atomicPublishFile(stagedTarget, targetFilePath);
      published = true;
      return {
        ok: true,
        mode: 'delta',
        fallbackUsed: false,
        fallbackReason: '',
        targetFilePath,
        targetSha256: diskSha,
        targetSize: reconstructed.length,
        patchBytesUsed: assembledPatch.length,
        preservedCurrentRuntime: true,
      };
    } catch (error) {
      fallbackReason = error instanceof DeltaUpdateError ? error.code : 'delta_apply_failed';
      deltaErrorDetail = error.message;
    }

    // 3. Automatic fallback to full package — strictly verified before atomic publish.
    if (typeof resolvedFullProvider !== 'function') {
      return {
        ok: false,
        mode: 'failed',
        fallbackUsed: true,
        fallbackReason,
        deltaError: deltaErrorDetail,
        error: 'Delta update failed and no fullPackageProvider is configured',
        preservedCurrentRuntime: true,
      };
    }

    try {
      const stagedFull = path.join(stagingRoot, 'full-fallback.bin');
      const fullPayload = await resolvedFullProvider(manifest.fullPackage, manifest, fallbackReason);
      await materializeToFile(fullPayload, stagedFull);

      const fullSha = await sha256File(stagedFull);
      if (fullSha !== manifest.fullPackage.sha256) {
        throw new DeltaUpdateError(
          'full_package_sha256_mismatch',
          `Full package SHA-256 mismatch: expected ${manifest.fullPackage.sha256}, got ${fullSha}`,
        );
      }
      const fullInfo = await stat(stagedFull);
      if (fullInfo.size > maxOutputBytes) {
        throw new DeltaUpdateError(
          'full_package_size_mismatch',
          `Full package size (${fullInfo.size}) exceeds maxOutputBytes (${maxOutputBytes})`,
        );
      }
      if (manifest.fullPackage.size !== undefined && fullInfo.size !== manifest.fullPackage.size) {
        throw new DeltaUpdateError(
          'full_package_size_mismatch',
          `Full package size mismatch: expected ${manifest.fullPackage.size}, got ${fullInfo.size}`,
        );
      }

      await atomicPublishFile(stagedFull, targetFilePath);
      published = true;
      return {
        ok: true,
        mode: 'full_fallback',
        fallbackUsed: true,
        fallbackReason,
        deltaError: deltaErrorDetail,
        targetFilePath,
        targetSha256: fullSha,
        targetSize: fullInfo.size,
        preservedCurrentRuntime: true,
      };
    } catch (fallbackError) {
      return {
        ok: false,
        mode: 'failed',
        fallbackUsed: true,
        fallbackReason,
        deltaError: deltaErrorDetail,
        error: fallbackError.message,
        preservedCurrentRuntime: true,
      };
    }
  } finally {
    const protectedPaths = new Set([normalizePathForCompare(targetFilePath)]);
    if (baseFilePath && typeof baseFilePath === 'string') {
      protectedPaths.add(normalizePathForCompare(baseFilePath));
    }
    for (const filePath of internalCompletedFiles) {
      const norm = normalizePathForCompare(filePath);
      if (
        !protectedPaths.has(norm) &&
        (!currentRuntimeDir || !isPathInsideOrEqual(filePath, currentRuntimeDir))
      ) {
        await rm(filePath, { force: true }).catch(() => {});
      }
    }
    if (published) {
      for (const stateDirPath of internalStateDirsToCleanOnPublish) {
        if (!currentRuntimeDir || !isPathInsideOrEqual(stateDirPath, currentRuntimeDir)) {
          await rm(stateDirPath, { recursive: true, force: true }).catch(() => {});
        }
      }
    }
    await rm(stagingRoot, { recursive: true, force: true }).catch(() => {});
    if (
      internalResumeDirTouched &&
      internalResumeDir &&
      (!currentRuntimeDir || !isPathInsideOrEqual(internalResumeDir, currentRuntimeDir))
    ) {
      await rmdir(internalResumeDir).catch(() => {});
    }
  }
}
