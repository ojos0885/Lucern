/**
 * Lucern Desktop Multi-Thread HTTP Range Downloader (Pure Node ESM, zero external deps).
 *
 * Capabilities:
 * - Probes `Accept-Ranges: bytes` & `Content-Length` via `HEAD` (with `GET Range: bytes=0-0`
 *   fallback for servers/CDNs that reject HEAD or omit Accept-Ranges on HEAD).
 * - Automatically spawns 4–6 concurrent HTTP Range chunk workers (bounded worker pool).
 * - Persists chunk metadata (`meta.json`) and partial files (`part-XXXX.bin`) to disk for
 *   true cross-restart / post-disconnect resume without re-fetching completed chunks.
 * - Seamlessly falls back to single-stream download with retry when the origin ignores
 *   Range (200 OK), disables Range (`Accept-Ranges: none`), omits Content-Length, or
 *   fails Range chunks mid-transfer — while preserving `.dlparts` if the entire network
 *   drops so a later invocation can still resume.
 * - Verifies exact byte length and streaming SHA-256 BEFORE atomic publish to `destPath`.
 */

import { createHash, randomUUID } from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import { mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import http from 'node:http';
import https from 'node:https';
import path from 'node:path';

export const DEFAULT_RANGE_CONCURRENCY = 6;
export const MIN_RANGE_CONCURRENCY = 1;
export const MAX_RANGE_CONCURRENCY = 8;
export const DEFAULT_MIN_CHUNK_BYTES = 256 * 1024;
export const DEFAULT_MAX_CHUNK_BYTES = 8 * 1024 * 1024;
export const DEFAULT_MIN_RANGE_FILE_SIZE = 1024 * 1024;
export const DEFAULT_TIMEOUT_MS = 30_000;
export const DEFAULT_MAX_REDIRECTS = 8;
export const DEFAULT_MAX_CHUNK_RETRIES = 2;
export const DEFAULT_MAX_SINGLE_RETRIES = 2;

const HEX64_RE = /^[a-f0-9]{64}$/i;
const CONTENT_RANGE_RE = /^bytes\s+(\d+)-(\d+)\/(\d+|\*)$/i;
const REDIRECT_STATUSES = new Set([301, 302, 303, 307, 308]);
const RETRYABLE_HTTP_STATUSES = new Set([408, 429, 500, 502, 503, 504]);
const MAX_PLANNED_CHUNKS = 256;
const DEFAULT_USER_AGENT = 'Lucern-Desktop-Updater/1.4';

export class RangeDownloadError extends Error {
  constructor(code, message, cause) {
    super(message, cause ? { cause } : undefined);
    this.name = 'RangeDownloadError';
    this.code = code;
  }
}

function clampInt(value, fallback, min, max) {
  const num = typeof value === 'number' && Number.isFinite(value) ? Math.trunc(value) : fallback;
  return Math.max(min, Math.min(max, num));
}

function normalizeHeader(value) {
  if (Array.isArray(value)) return String(value[0] ?? '').trim();
  return typeof value === 'string' ? value.trim() : '';
}

function parsePositiveIntHeader(value) {
  const raw = normalizeHeader(value);
  if (!/^\d+$/.test(raw)) return null;
  const num = Number(raw);
  return Number.isSafeInteger(num) && num >= 0 ? num : null;
}

function sleep(ms, signal) {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new RangeDownloadError('aborted', 'Download aborted'));
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new RangeDownloadError('aborted', 'Download aborted'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function endWriteStream(stream) {
  return new Promise((resolve, reject) => {
    if (!stream || stream.closed) {
      resolve();
      return;
    }
    let settled = false;
    const done = err => {
      if (settled) return;
      settled = true;
      stream.off('close', onClose);
      stream.off('error', onError);
      if (err) reject(err);
      else resolve();
    };
    const onClose = () => done(null);
    const onError = err => done(err);
    stream.once('close', onClose);
    stream.once('error', onError);
    stream.end();
  });
}

function closeWriteStream(stream, { flush = false } = {}) {
  return new Promise(resolve => {
    if (!stream || stream.closed) {
      resolve();
      return;
    }
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      resolve();
    };
    stream.once('close', done);
    stream.once('error', done);
    if (flush && !stream.destroyed && !stream.errored && !stream.writableEnded) {
      stream.end();
    } else {
      stream.destroy();
    }
  });
}

function stripSensitiveHeaders(headers) {
  const sanitized = {};
  for (const [key, value] of Object.entries(headers || {})) {
    const lower = key.toLowerCase();
    if (lower === 'authorization' || lower === 'proxy-authorization' || lower === 'cookie') {
      continue;
    }
    sanitized[key] = value;
  }
  return sanitized;
}

function headersForTargetUrl(originalUrl, targetUrl, headers) {
  try {
    if (new URL(originalUrl).origin !== new URL(targetUrl).origin) {
      return stripSensitiveHeaders(headers);
    }
  } catch {
    return stripSensitiveHeaders(headers);
  }
  return headers;
}

function assertAllowedUrl(rawUrl, { allowedHosts = null, allowHttp = true } = {}) {
  let parsed;
  try {
    parsed = new URL(String(rawUrl));
  } catch (error) {
    throw new RangeDownloadError('disallowed_url', `Invalid download URL: ${rawUrl}`, error);
  }
  const proto = parsed.protocol.toLowerCase();
  if (proto !== 'https:' && !(allowHttp && proto === 'http:')) {
    throw new RangeDownloadError('disallowed_url', `Disallowed download protocol: ${proto}`);
  }
  if (Array.isArray(allowedHosts) && allowedHosts.length > 0) {
    const host = parsed.hostname.toLowerCase();
    const allowed = allowedHosts.some(h => String(h || '').trim().toLowerCase() === host);
    if (!allowed) {
      throw new RangeDownloadError('disallowed_url', `Download host not allowed: ${host}`);
    }
  }
  return parsed;
}

/**
 * Issue a single HTTP/HTTPS request with redirect following, host allowlist enforcement,
 * timeout, and AbortSignal cancellation. Caller is responsible for consuming or destroying `res`.
 */
async function openHttpResponse({
  url,
  method = 'GET',
  headers = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
  maxRedirects = DEFAULT_MAX_REDIRECTS,
  allowedHosts = null,
  allowHttp = true,
  signal = null,
}) {
  let currentUrl = assertAllowedUrl(url, { allowedHosts, allowHttp }).href;
  let activeHeaders = { ...headers };

  for (let hop = 0; hop <= maxRedirects; hop += 1) {
    if (signal?.aborted) {
      throw new RangeDownloadError('aborted', 'Download aborted');
    }
    const parsed = assertAllowedUrl(currentUrl, { allowedHosts, allowHttp });
    const transport = parsed.protocol === 'https:' ? https : http;

    const res = await new Promise((resolve, reject) => {
      let settled = false;
      const finish = (err, value) => {
        if (settled) return;
        settled = true;
        signal?.removeEventListener('abort', onAbort);
        if (err) reject(err);
        else resolve(value);
      };

      const onTimeout = () => {
        req.destroy();
        finish(new RangeDownloadError('network_error', `HTTP ${method} timed out after ${timeoutMs}ms`));
      };

      const req = transport.request(
        parsed,
        {
          method,
          headers: {
            'User-Agent': DEFAULT_USER_AGENT,
            'Accept-Encoding': 'identity',
            ...activeHeaders,
          },
          timeout: timeoutMs,
        },
        response => {
          req.setTimeout(0);
          req.off('timeout', onTimeout);
          finish(null, response);
        },
      );

      const onAbort = () => {
        req.destroy();
        finish(new RangeDownloadError('aborted', 'Download aborted'));
      };
      if (signal) {
        if (signal.aborted) {
          onAbort();
          return;
        }
        signal.addEventListener('abort', onAbort, { once: true });
      }

      req.on('timeout', onTimeout);
      req.on('error', err => {
        if (signal?.aborted) {
          finish(new RangeDownloadError('aborted', 'Download aborted', err));
        } else {
          finish(new RangeDownloadError('network_error', `HTTP ${method} error: ${err.message}`, err));
        }
      });
      req.end();
    });

    if (REDIRECT_STATUSES.has(res.statusCode) && res.headers.location) {
      const nextParsed = new URL(res.headers.location, currentUrl);
      res.resume();
      res.destroy();
      if (hop === maxRedirects) {
        throw new RangeDownloadError('too_many_redirects', `Exceeded ${maxRedirects} redirects`);
      }
      assertAllowedUrl(nextParsed.href, { allowedHosts, allowHttp });
      if (nextParsed.origin !== parsed.origin) {
        activeHeaders = stripSensitiveHeaders(activeHeaders);
      }
      currentUrl = nextParsed.href;
      continue;
    }

    return { res, resolvedUrl: currentUrl };
  }

  throw new RangeDownloadError('too_many_redirects', `Exceeded ${maxRedirects} redirects`);
}

function parseContentRange(headerValue) {
  const raw = normalizeHeader(headerValue);
  const match = CONTENT_RANGE_RE.exec(raw);
  if (!match) return null;
  const start = Number(match[1]);
  const end = Number(match[2]);
  const total = match[3] === '*' ? null : Number(match[3]);
  if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || end < start) return null;
  if (total !== null && (!Number.isSafeInteger(total) || total <= end)) return null;
  return { start, end, total };
}

/**
 * Probe remote resource for HTTP Range (`Accept-Ranges: bytes`) and `Content-Length`.
 * Falls back from `HEAD` to `GET Range: bytes=0-0` when `HEAD` is rejected or ambiguous.
 */
export async function probeRangeSupport(url, options = {}) {
  const {
    headers = {},
    timeoutMs = DEFAULT_TIMEOUT_MS,
    maxRedirects = DEFAULT_MAX_REDIRECTS,
    allowedHosts = null,
    allowHttp = true,
    signal = null,
  } = options;

  let headResolvedUrl = url;
  let headLength = null;
  let headEtag = '';
  let headLastModified = '';
  let needsRangeGetProbe = false;

  try {
    const { res, resolvedUrl } = await openHttpResponse({
      url,
      method: 'HEAD',
      headers,
      timeoutMs,
      maxRedirects,
      allowedHosts,
      allowHttp,
      signal,
    });
    headResolvedUrl = resolvedUrl;
    const status = res.statusCode ?? 0;
    const acceptRanges = normalizeHeader(res.headers['accept-ranges']).toLowerCase();
    const contentEncoding = normalizeHeader(res.headers['content-encoding']).toLowerCase();
    const rawHeadLength = parsePositiveIntHeader(res.headers['content-length']);
    const rawHeadEtag = normalizeHeader(res.headers['etag']);
    const rawHeadLastModified = normalizeHeader(res.headers['last-modified']);
    res.resume();
    res.destroy();

    if (status === 404 || status === 410) {
      throw new RangeDownloadError('http_error', `Remote asset returned HTTP ${status}`);
    }
    if (status >= 200 && status < 300) {
      headLength = rawHeadLength;
      headEtag = rawHeadEtag;
      headLastModified = rawHeadLastModified;
      if (contentEncoding && contentEncoding !== 'identity') {
        return {
          supportsRange: false,
          totalBytes: headLength,
          resolvedUrl,
          probeMethod: 'HEAD',
          etag: headEtag,
          lastModified: headLastModified,
          statusCode: status,
          reason: 'encoded_response',
        };
      }
      if (acceptRanges === 'none') {
        return {
          supportsRange: false,
          totalBytes: headLength,
          resolvedUrl,
          probeMethod: 'HEAD',
          etag: headEtag,
          lastModified: headLastModified,
          statusCode: status,
          reason: 'accept_ranges_none',
        };
      }
      if (acceptRanges.includes('bytes') && headLength !== null) {
        return {
          supportsRange: headLength > 0,
          totalBytes: headLength,
          resolvedUrl,
          probeMethod: 'HEAD',
          etag: headEtag,
          lastModified: headLastModified,
          statusCode: status,
          reason: headLength > 0 ? '' : 'empty_file',
        };
      }
      // HEAD omitted Accept-Ranges or Content-Length — probe with Range: bytes=0-0.
      needsRangeGetProbe = true;
    } else if (status === 405 || status === 403 || status === 501 || status === 400) {
      needsRangeGetProbe = true;
    } else {
      return {
        supportsRange: false,
        totalBytes: null,
        resolvedUrl,
        probeMethod: 'HEAD',
        etag: '',
        lastModified: '',
        statusCode: status,
        reason: `head_status_${status}`,
      };
    }
  } catch (error) {
    if (error instanceof RangeDownloadError && (error.code === 'disallowed_url' || error.code === 'aborted' || error.code === 'http_error')) {
      throw error;
    }
    needsRangeGetProbe = true;
  }

  if (!needsRangeGetProbe) {
    return {
      supportsRange: false,
      totalBytes: headLength,
      resolvedUrl: headResolvedUrl,
      probeMethod: 'HEAD',
      etag: headEtag,
      lastModified: headLastModified,
      statusCode: 0,
      reason: 'range_not_advertised',
    };
  }

  // Lightweight 1-byte Range probe (`GET Range: bytes=0-0`).
  // Always issue the GET probe against the original `url` (with original `headers`) rather than
  // `headResolvedUrl`, because CDNs / object stores (S3, R2, Azure Blob, GitHub Releases) often
  // issue verb-bound presigned redirect URLs where a HEAD-signed redirect returns 403 to GET.
  const { res, resolvedUrl } = await openHttpResponse({
    url,
    method: 'GET',
    headers: { ...headers, Range: 'bytes=0-0' },
    timeoutMs,
    maxRedirects,
    allowedHosts,
    allowHttp,
    signal,
  });
  const status = res.statusCode ?? 0;
  const contentRange = parseContentRange(res.headers['content-range']);
  const contentLength = parsePositiveIntHeader(res.headers['content-length']);
  const contentEncoding = normalizeHeader(res.headers['content-encoding']).toLowerCase();
  const etag = normalizeHeader(res.headers['etag']) || headEtag;
  const lastModified = normalizeHeader(res.headers['last-modified']) || headLastModified;
  // Never drain a full 200 OK body during probe; abort the socket immediately.
  res.destroy();

  if (status === 206 && contentRange && contentRange.start === 0 && contentRange.end === 0 && (!contentEncoding || contentEncoding === 'identity')) {
    const totalBytes = contentRange.total ?? headLength;
    return {
      supportsRange: totalBytes !== null && totalBytes > 0,
      totalBytes,
      resolvedUrl,
      probeMethod: 'GET',
      etag,
      lastModified,
      statusCode: 206,
      reason: totalBytes !== null && totalBytes > 0 ? '' : 'missing_total_bytes',
    };
  }
  if (status === 200) {
    return {
      supportsRange: false,
      totalBytes: contentLength ?? headLength,
      resolvedUrl,
      probeMethod: 'GET',
      etag,
      lastModified,
      statusCode: 200,
      reason: 'range_ignored',
    };
  }
  if (status === 404 || status === 410) {
    throw new RangeDownloadError('http_error', `Remote asset returned HTTP ${status}`);
  }
  return {
    supportsRange: false,
    totalBytes: headLength,
    resolvedUrl,
    probeMethod: 'GET',
    etag,
    lastModified,
    statusCode: status,
    reason: `probe_status_${status}`,
  };
}

/**
 * Partition `totalBytes` into inclusive HTTP byte-range descriptors (`bytes=start-end`).
 */
export function planRangeChunks(
  totalBytes,
  {
    concurrency = DEFAULT_RANGE_CONCURRENCY,
    minChunkBytes = DEFAULT_MIN_CHUNK_BYTES,
    maxChunkBytes = DEFAULT_MAX_CHUNK_BYTES,
  } = {},
) {
  if (!Number.isSafeInteger(totalBytes) || totalBytes <= 0) {
    return [];
  }
  const safeConcurrency = clampInt(concurrency, DEFAULT_RANGE_CONCURRENCY, MIN_RANGE_CONCURRENCY, MAX_RANGE_CONCURRENCY);
  const safeMinChunk = clampInt(minChunkBytes, DEFAULT_MIN_CHUNK_BYTES, 1024, 64 * 1024 * 1024);
  const safeMaxChunk = Math.max(safeMinChunk, clampInt(maxChunkBytes, DEFAULT_MAX_CHUNK_BYTES, safeMinChunk, 64 * 1024 * 1024));

  let chunkCount;
  if (totalBytes < safeMinChunk * 2 || safeConcurrency === 1) {
    chunkCount = 1;
  } else {
    const minForConcurrency = Math.min(safeConcurrency, Math.floor(totalBytes / safeMinChunk));
    const minForMaxChunk = Math.ceil(totalBytes / safeMaxChunk);
    chunkCount = Math.min(MAX_PLANNED_CHUNKS, Math.max(1, minForConcurrency, minForMaxChunk));
  }

  const baseSize = Math.floor(totalBytes / chunkCount);
  const remainder = totalBytes % chunkCount;
  const chunks = [];
  let cursor = 0;
  for (let i = 0; i < chunkCount; i += 1) {
    const size = baseSize + (i < remainder ? 1 : 0);
    const start = cursor;
    const end = cursor + size - 1;
    chunks.push({ index: i, start, end, size });
    cursor += size;
  }
  return chunks;
}

function partFilePath(stateDir, index) {
  return path.join(stateDir, `part-${String(index).padStart(4, '0')}.bin`);
}

function metaFilePath(stateDir) {
  return path.join(stateDir, 'meta.json');
}

async function readExistingMeta(stateDir) {
  try {
    const raw = JSON.parse(await readFile(metaFilePath(stateDir), 'utf8'));
    if (!raw || raw.version !== 1 || !Array.isArray(raw.chunks) || raw.chunks.length === 0) return null;
    return raw;
  } catch {
    return null;
  }
}

function isMetaCompatible(meta, { url, totalBytes, etag, lastModified, expectedSha256 }) {
  if (!meta || meta.totalBytes !== totalBytes) return false;
  if (meta.url !== url) return false;
  const prevSha = String(meta.expectedSha256 || '').trim().toLowerCase();
  const currSha = String(expectedSha256 || '').trim().toLowerCase();
  if (prevSha !== currSha) return false;

  const prevEtag = String(meta.etag || '').trim();
  const currEtag = String(etag || '').trim();
  const prevLastMod = String(meta.lastModified || '').trim();
  const currLastMod = String(lastModified || '').trim();

  if (prevEtag && currEtag && prevEtag !== currEtag) return false;
  if (prevLastMod && currLastMod && prevLastMod !== currLastMod) return false;
  if (Boolean(prevEtag) !== Boolean(currEtag)) {
    const pinnedBySha = Boolean(currSha);
    const pinnedByLastMod = Boolean(prevLastMod && currLastMod && prevLastMod === currLastMod);
    if (!pinnedBySha && !pinnedByLastMod) return false;
  }
  // Validate chunk continuity
  let cursor = 0;
  for (let i = 0; i < meta.chunks.length; i += 1) {
    const c = meta.chunks[i];
    if (!c || c.index !== i || c.start !== cursor || c.end < c.start || c.size !== c.end - c.start + 1) {
      return false;
    }
    cursor += c.size;
  }
  return cursor === totalBytes;
}

async function fileSizeIfExists(filePath) {
  try {
    const info = await stat(filePath);
    return info.isFile() ? info.size : -1;
  } catch {
    return 0;
  }
}

async function streamRangeChunk({
  url,
  chunk,
  partPath,
  totalBytes,
  expectedEtag,
  headers,
  timeoutMs,
  maxRedirects,
  allowedHosts,
  allowHttp,
  signal,
  onChunkBytes,
}) {
  let existingSize = await fileSizeIfExists(partPath);
  if (existingSize < 0 || existingSize > chunk.size) {
    await rm(partPath, { force: true });
    existingSize = 0;
  }
  onChunkBytes?.(existingSize);
  if (existingSize === chunk.size) {
    return { downloaded: 0, resumed: chunk.size, resolvedUrl: url };
  }

  const reqStart = chunk.start + existingSize;
  const expectedRemaining = chunk.end - reqStart + 1;

  const { res, resolvedUrl } = await openHttpResponse({
    url,
    method: 'GET',
    headers: {
      ...headers,
      Range: `bytes=${reqStart}-${chunk.end}`,
    },
    timeoutMs,
    maxRedirects,
    allowedHosts,
    allowHttp,
    signal,
  });

  const status = res.statusCode ?? 0;
  if (status === 200) {
    res.destroy();
    throw new RangeDownloadError('range_ignored', `Server returned 200 OK instead of 206 for Range bytes=${reqStart}-${chunk.end}`);
  }
  if (status !== 206) {
    res.destroy();
    const err = new RangeDownloadError(
      RETRYABLE_HTTP_STATUSES.has(status) ? 'http_retryable' : 'http_error',
      `Range request for chunk #${chunk.index} returned HTTP ${status}`,
    );
    err.statusCode = status;
    err.resolvedUrl = resolvedUrl;
    throw err;
  }

  const contentEncoding = normalizeHeader(res.headers['content-encoding']).toLowerCase();
  if (contentEncoding && contentEncoding !== 'identity') {
    res.destroy();
    throw new RangeDownloadError('range_mismatch', `Unexpected Content-Encoding "${contentEncoding}" on Range chunk #${chunk.index}`);
  }

  const respEtag = normalizeHeader(res.headers['etag']);
  if (expectedEtag && respEtag && respEtag !== expectedEtag) {
    res.destroy();
    throw new RangeDownloadError('range_mismatch', `ETag changed mid-download (${expectedEtag} -> ${respEtag})`);
  }

  const cr = parseContentRange(res.headers['content-range']);
  if (!cr || cr.start !== reqStart || cr.end !== chunk.end || (cr.total !== null && cr.total !== totalBytes)) {
    res.destroy();
    throw new RangeDownloadError(
      'range_mismatch',
      `Invalid Content-Range "${normalizeHeader(res.headers['content-range'])}" for chunk #${chunk.index} (expected bytes ${reqStart}-${chunk.end}/${totalBytes})`,
    );
  }

  const respContentLength = parsePositiveIntHeader(res.headers['content-length']);
  if (respContentLength !== null && respContentLength !== expectedRemaining) {
    res.destroy();
    throw new RangeDownloadError(
      'range_mismatch',
      `Chunk #${chunk.index} Content-Length ${respContentLength} != expected ${expectedRemaining}`,
    );
  }

  const writer = createWriteStream(partPath, { flags: existingSize > 0 ? 'a' : 'w' });
  let received = 0;
  let idleTimer = null;

  const resetIdleTimer = () => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      res.destroy(new RangeDownloadError('network_error', `Chunk #${chunk.index} stalled for ${timeoutMs}ms`));
    }, timeoutMs);
  };

  const onAbort = () => {
    res.destroy(new RangeDownloadError('aborted', 'Download aborted'));
  };

  try {
    if (signal) {
      if (signal.aborted) {
        onAbort();
      } else {
        signal.addEventListener('abort', onAbort, { once: true });
      }
    }
    resetIdleTimer();

    await new Promise((resolve, reject) => {
      let failed = false;
      const fail = err => {
        if (failed) return;
        failed = true;
        reject(err);
      };

      res.on('data', buf => {
        resetIdleTimer();
        received += buf.length;
        if (received > expectedRemaining) {
          const overflow = new RangeDownloadError(
            'range_mismatch',
            `Chunk #${chunk.index} exceeded declared byte range (${received} > ${expectedRemaining})`,
          );
          res.destroy(overflow);
          fail(overflow);
          return;
        }
        onChunkBytes?.(existingSize + received);
        if (!writer.write(buf)) {
          res.pause();
          writer.once('drain', () => {
            if (!failed) res.resume();
          });
        }
      });

      res.once('error', err => {
        fail(
          err instanceof RangeDownloadError
            ? err
            : new RangeDownloadError('network_error', `Chunk #${chunk.index} stream error: ${err.message}`, err),
        );
      });

      writer.once('error', err => {
        res.destroy();
        fail(new RangeDownloadError('io_error', `Failed writing chunk #${chunk.index}: ${err.message}`, err));
      });

      res.once('end', () => {
        if (failed) return;
        if (!res.complete || received !== expectedRemaining) {
          fail(
            new RangeDownloadError(
              'network_error',
              `Chunk #${chunk.index} ended prematurely (${received}/${expectedRemaining} bytes, complete=${res.complete})`,
            ),
          );
          return;
        }
        endWriteStream(writer).then(
          () => resolve(),
          err => fail(new RangeDownloadError('io_error', `Failed closing chunk #${chunk.index}: ${err.message}`, err)),
        );
      });

      res.once('close', () => {
        if (!failed && (!res.complete || received !== expectedRemaining)) {
          fail(
            new RangeDownloadError(
              'network_error',
              `Chunk #${chunk.index} closed prematurely (${received}/${expectedRemaining} bytes)`,
            ),
          );
        }
      });
    });
  } catch (error) {
    res.destroy();
    const shouldFlush = error instanceof RangeDownloadError && (error.code === 'network_error' || error.code === 'aborted');
    await closeWriteStream(writer, { flush: shouldFlush });
    throw error;
  } finally {
    if (idleTimer) clearTimeout(idleTimer);
    signal?.removeEventListener('abort', onAbort);
  }

  return { downloaded: received, resumed: existingSize, resolvedUrl };
}

async function assembleAndVerifyParts({ chunks, stateDir, destPath, totalBytes, expectedSha256, expectedSize }) {
  await mkdir(path.dirname(destPath), { recursive: true });
  const tempPath = `${destPath}.assembling-${randomUUID()}`;
  const writer = createWriteStream(tempPath);
  const hash = createHash('sha256');
  let assembledBytes = 0;

  try {
    for (const chunk of chunks) {
      const partPath = partFilePath(stateDir, chunk.index);
      const partSize = await fileSizeIfExists(partPath);
      if (partSize !== chunk.size) {
        throw new RangeDownloadError(
          'size_mismatch',
          `Chunk #${chunk.index} size ${partSize} != planned ${chunk.size}`,
        );
      }
      for await (const buf of createReadStream(partPath, { highWaterMark: 256 * 1024 })) {
        hash.update(buf);
        assembledBytes += buf.length;
        if (!writer.write(buf)) {
          await new Promise((resolve, reject) => {
            const onDrain = () => { writer.off('error', onErr); resolve(); };
            const onErr = err => { writer.off('drain', onDrain); reject(err); };
            writer.once('drain', onDrain);
            writer.once('error', onErr);
          });
        }
      }
    }
    await endWriteStream(writer);
  } catch (error) {
    await closeWriteStream(writer);
    await rm(tempPath, { force: true }).catch(() => {});
    throw error;
  }

  if (assembledBytes !== totalBytes) {
    await rm(tempPath, { force: true }).catch(() => {});
    await rm(stateDir, { recursive: true, force: true }).catch(() => {});
    throw new RangeDownloadError('size_mismatch', `Assembled size ${assembledBytes} != expected ${totalBytes}`);
  }
  if (expectedSize !== null && expectedSize !== undefined && assembledBytes !== expectedSize) {
    await rm(tempPath, { force: true }).catch(() => {});
    await rm(stateDir, { recursive: true, force: true }).catch(() => {});
    throw new RangeDownloadError('size_mismatch', `Downloaded size ${assembledBytes} != expectedSize ${expectedSize}`);
  }

  const actualSha256 = hash.digest('hex');
  if (expectedSha256 && actualSha256 !== expectedSha256.toLowerCase()) {
    await rm(tempPath, { force: true }).catch(() => {});
    await rm(stateDir, { recursive: true, force: true }).catch(() => {});
    throw new RangeDownloadError(
      'sha256_mismatch',
      `Downloaded SHA-256 mismatch: expected ${expectedSha256.toLowerCase()}, got ${actualSha256}`,
    );
  }

  await rename(tempPath, destPath);
  await rm(stateDir, { recursive: true, force: true }).catch(() => {});
  return { sha256: actualSha256, totalBytes: assembledBytes };
}

async function downloadSingleStream({
  url,
  originalUrl = url,
  originalHeaders = null,
  destPath,
  stateDir,
  expectedSha256,
  expectedSize,
  headers,
  timeoutMs,
  maxRedirects,
  maxRetries,
  retryDelayMs,
  allowedHosts,
  allowHttp,
  signal,
  onProgress,
  fallbackReason,
}) {
  await mkdir(path.dirname(destPath), { recursive: true });
  let lastError = null;
  let activeUrl = url;
  let activeHeaders = headers;
  let refreshedToOriginal = false;

  for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
    if (signal?.aborted) {
      throw new RangeDownloadError('aborted', 'Download aborted');
    }
    const tempPath = `${destPath}.single-${randomUUID()}.tmp`;
    let writer = null;
    let res = null;
    let idleTimer = null;
    let onAbort = null;

    try {
      const opened = await openHttpResponse({
        url: activeUrl,
        method: 'GET',
        headers: activeHeaders,
        timeoutMs,
        maxRedirects,
        allowedHosts,
        allowHttp,
        signal,
      });
      res = opened.res;
      const resolvedUrl = opened.resolvedUrl;
      const status = res.statusCode ?? 0;
      if (status < 200 || status >= 300) {
        res.destroy();
        const err = new RangeDownloadError(
          RETRYABLE_HTTP_STATUSES.has(status) ? 'http_retryable' : 'http_error',
          `Single-stream download returned HTTP ${status}`,
        );
        err.statusCode = status;
        throw err;
      }

      const contentLength = parsePositiveIntHeader(res.headers['content-length']);
      const reportedTotal = contentLength ?? expectedSize ?? 0;
      writer = createWriteStream(tempPath);
      const hash = createHash('sha256');
      let received = 0;

      const resetIdleTimer = () => {
        if (idleTimer) clearTimeout(idleTimer);
        idleTimer = setTimeout(() => {
          res.destroy(new RangeDownloadError('network_error', `Single-stream download stalled for ${timeoutMs}ms`));
        }, timeoutMs);
      };
      onAbort = () => {
        res.destroy(new RangeDownloadError('aborted', 'Download aborted'));
      };
      if (signal) {
        if (signal.aborted) onAbort();
        else signal.addEventListener('abort', onAbort, { once: true });
      }
      resetIdleTimer();

      await new Promise((resolve, reject) => {
        let failed = false;
        const fail = err => {
          if (failed) return;
          failed = true;
          reject(err);
        };

        res.on('data', buf => {
          resetIdleTimer();
          received += buf.length;
          hash.update(buf);
          onProgress?.({
            downloadedBytes: received,
            totalBytes: reportedTotal,
            percent: reportedTotal > 0 ? Math.min(100, Math.round((received / reportedTotal) * 1000) / 10) : 0,
            activeThreads: 1,
            resumedBytes: 0,
            mode: 'single',
            completedChunks: 0,
            totalChunks: 1,
          });
          if (!writer.write(buf)) {
            res.pause();
            writer.once('drain', () => {
              if (!failed) res.resume();
            });
          }
        });

        res.once('error', err => {
          fail(
            err instanceof RangeDownloadError
              ? err
              : new RangeDownloadError('network_error', `Single-stream error: ${err.message}`, err),
          );
        });

        writer.once('error', err => {
          res.destroy();
          fail(new RangeDownloadError('io_error', `Failed writing single-stream file: ${err.message}`, err));
        });

        res.once('end', () => {
          if (failed) return;
          if (!res.complete) {
            fail(new RangeDownloadError('network_error', `Single-stream response ended prematurely at ${received} bytes`));
            return;
          }
          if (contentLength !== null && received !== contentLength) {
            fail(new RangeDownloadError('network_error', `Single-stream size ${received} != Content-Length ${contentLength}`));
            return;
          }
          endWriteStream(writer).then(
            () => resolve(),
            err => fail(new RangeDownloadError('io_error', `Failed closing single-stream file: ${err.message}`, err)),
          );
        });

        res.once('close', () => {
          if (!failed && !res.complete) {
            fail(new RangeDownloadError('network_error', `Single-stream connection closed prematurely at ${received} bytes`));
          }
        });
      });

      if (idleTimer) clearTimeout(idleTimer);
      if (onAbort) signal?.removeEventListener('abort', onAbort);

      if (expectedSize !== null && expectedSize !== undefined && received !== expectedSize) {
        await rm(tempPath, { force: true }).catch(() => {});
        if (stateDir) await rm(stateDir, { recursive: true, force: true }).catch(() => {});
        throw new RangeDownloadError('size_mismatch', `Downloaded size ${received} != expectedSize ${expectedSize}`);
      }

      const actualSha256 = hash.digest('hex');
      if (expectedSha256 && actualSha256 !== expectedSha256.toLowerCase()) {
        await rm(tempPath, { force: true }).catch(() => {});
        if (stateDir) await rm(stateDir, { recursive: true, force: true }).catch(() => {});
        throw new RangeDownloadError(
          'sha256_mismatch',
          `Downloaded SHA-256 mismatch: expected ${expectedSha256.toLowerCase()}, got ${actualSha256}`,
        );
      }

      await rename(tempPath, destPath);
      if (stateDir) await rm(stateDir, { recursive: true, force: true }).catch(() => {});

      onProgress?.({
        downloadedBytes: received,
        totalBytes: received,
        percent: 100,
        activeThreads: 0,
        resumedBytes: 0,
        mode: 'done',
        completedChunks: 1,
        totalChunks: 1,
      });

      return {
        destPath,
        sha256: actualSha256,
        totalBytes: received,
        mode: 'single',
        concurrencyUsed: 1,
        totalChunks: 1,
        resumedBytes: 0,
        downloadedBytes: received,
        fallbackReason: fallbackReason || '',
        resolvedUrl,
      };
    } catch (error) {
      if (idleTimer) clearTimeout(idleTimer);
      if (onAbort) signal?.removeEventListener('abort', onAbort);
      if (res) res.destroy();
      if (writer) await closeWriteStream(writer);
      await rm(tempPath, { force: true }).catch(() => {});
      lastError = error;

      const expiredSingleRedirect =
        activeUrl !== originalUrl &&
        !refreshedToOriginal &&
        error instanceof RangeDownloadError &&
        error.code === 'http_error' &&
        (error.statusCode === 401 || error.statusCode === 403 || error.statusCode === 410);
      if (expiredSingleRedirect) {
        refreshedToOriginal = true;
        activeUrl = originalUrl;
        activeHeaders = originalHeaders ?? headers;
        attempt -= 1;
        continue;
      }

      const retryable =
        error instanceof RangeDownloadError &&
        (error.code === 'network_error' || error.code === 'http_retryable');
      if (!retryable || attempt >= maxRetries) {
        throw error;
      }
      await sleep(retryDelayMs * (attempt + 1), signal);
    }
  }

  throw lastError;
}

/**
 * Download a file using 4–6 concurrent HTTP Range chunk workers with persistent on-disk
 * resume, streaming SHA-256 verification, and automatic seamless fallback to single-stream
 * download when the server does not support Range or fails Range chunks mid-transfer.
 */
export async function downloadFileWithRange({
  url,
  destPath,
  expectedSha256 = '',
  expectedSize = null,
  concurrency = DEFAULT_RANGE_CONCURRENCY,
  minChunkBytes = DEFAULT_MIN_CHUNK_BYTES,
  maxChunkBytes = DEFAULT_MAX_CHUNK_BYTES,
  minRangeFileSize = DEFAULT_MIN_RANGE_FILE_SIZE,
  resume = true,
  stateDir = '',
  fallbackToSingleStream = true,
  headers = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
  maxRedirects = DEFAULT_MAX_REDIRECTS,
  maxChunkRetries = DEFAULT_MAX_CHUNK_RETRIES,
  maxSingleRetries = DEFAULT_MAX_SINGLE_RETRIES,
  retryDelayMs = 150,
  allowedHosts = null,
  allowHttp = true,
  signal = null,
  onProgress = null,
}) {
  if (!url || typeof url !== 'string') {
    throw new RangeDownloadError('invalid_arguments', 'url is required');
  }
  if (!destPath || typeof destPath !== 'string') {
    throw new RangeDownloadError('invalid_arguments', 'destPath is required');
  }
  const cleanSha = typeof expectedSha256 === 'string' ? expectedSha256.trim().toLowerCase() : '';
  if (cleanSha && !HEX64_RE.test(cleanSha)) {
    throw new RangeDownloadError('invalid_arguments', `Invalid expectedSha256: ${expectedSha256}`);
  }
  const safeConcurrency = clampInt(concurrency, DEFAULT_RANGE_CONCURRENCY, MIN_RANGE_CONCURRENCY, MAX_RANGE_CONCURRENCY);
  const resolvedDest = path.resolve(destPath);
  const resolvedStateDir = stateDir ? path.resolve(stateDir) : `${resolvedDest}.dlparts`;

  assertAllowedUrl(url, { allowedHosts, allowHttp });

  onProgress?.({
    downloadedBytes: 0,
    totalBytes: expectedSize ?? 0,
    percent: 0,
    activeThreads: 0,
    resumedBytes: 0,
    mode: 'probing',
    completedChunks: 0,
    totalChunks: 0,
  });

  // 1. Probe Accept-Ranges & Content-Length.
  let probe = null;
  let probeFallbackReason = '';
  try {
    probe = await probeRangeSupport(url, {
      headers,
      timeoutMs,
      maxRedirects,
      allowedHosts,
      allowHttp,
      signal,
    });
  } catch (error) {
    if (error instanceof RangeDownloadError && (error.code === 'disallowed_url' || error.code === 'aborted' || error.code === 'http_error')) {
      throw error;
    }
    probeFallbackReason = error instanceof RangeDownloadError ? error.code : 'probe_failed';
  }

  const canUseRange =
    Boolean(probe?.supportsRange) &&
    Number.isSafeInteger(probe.totalBytes) &&
    probe.totalBytes > 0 &&
    safeConcurrency > 1 &&
    probe.totalBytes >= Math.max(0, Number(minRangeFileSize) || 0);

  const canReuseProbeUrl =
    probe?.probeMethod === 'GET' &&
    Boolean(probe?.resolvedUrl) &&
    probe.statusCode >= 200 &&
    probe.statusCode < 300;

  if (!canUseRange) {
    const reason = probeFallbackReason || probe?.reason || (probe?.totalBytes < minRangeFileSize ? 'below_range_threshold' : 'range_not_supported');
    const singleUrl = canReuseProbeUrl ? probe.resolvedUrl : url;
    return downloadSingleStream({
      url: singleUrl,
      originalUrl: url,
      originalHeaders: headers,
      destPath: resolvedDest,
      stateDir: resolvedStateDir,
      expectedSha256: cleanSha,
      expectedSize,
      headers: headersForTargetUrl(url, singleUrl, headers),
      timeoutMs,
      maxRedirects,
      maxRetries: maxSingleRetries,
      retryDelayMs,
      allowedHosts,
      allowHttp,
      signal,
      onProgress,
      fallbackReason: reason,
    });
  }

  // 2. Plan or restore chunk state on disk for resume.
  const totalBytes = probe.totalBytes;
  if (expectedSize !== null && expectedSize !== undefined && totalBytes !== expectedSize) {
    throw new RangeDownloadError('size_mismatch', `Remote Content-Length ${totalBytes} != expectedSize ${expectedSize}`);
  }

  let chunks = null;
  let resumedFromDisk = false;
  if (resume) {
    const existingMeta = await readExistingMeta(resolvedStateDir);
    if (
      isMetaCompatible(existingMeta, {
        url,
        totalBytes,
        etag: probe.etag,
        lastModified: probe.lastModified,
        expectedSha256: cleanSha,
      })
    ) {
      chunks = existingMeta.chunks;
      resumedFromDisk = true;
    }
  }

  if (!chunks) {
    await rm(resolvedStateDir, { recursive: true, force: true }).catch(() => {});
    await mkdir(resolvedStateDir, { recursive: true });
    chunks = planRangeChunks(totalBytes, {
      concurrency: safeConcurrency,
      minChunkBytes,
      maxChunkBytes,
    });
    await writeFile(
      metaFilePath(resolvedStateDir),
      JSON.stringify(
        {
          version: 1,
          url,
          totalBytes,
          etag: probe.etag,
          lastModified: probe.lastModified,
          expectedSha256: cleanSha,
          chunks,
        },
        null,
        2,
      ) + '\n',
      'utf8',
    );
  }

  // If planning yielded only 1 chunk, single-stream is strictly simpler & faster.
  if (chunks.length <= 1) {
    const singleUrl = canReuseProbeUrl ? probe.resolvedUrl : url;
    return downloadSingleStream({
      url: singleUrl,
      originalUrl: url,
      originalHeaders: headers,
      destPath: resolvedDest,
      stateDir: resolvedStateDir,
      expectedSha256: cleanSha,
      expectedSize,
      headers: headersForTargetUrl(url, singleUrl, headers),
      timeoutMs,
      maxRedirects,
      maxRetries: maxSingleRetries,
      retryDelayMs,
      allowedHosts,
      allowHttp,
      signal,
      onProgress,
      fallbackReason: 'single_chunk_plan',
    });
  }

  // Inspect existing parts on disk to compute resumed bytes and queue only unfinished chunks.
  const chunkBytes = new Array(chunks.length).fill(0);
  let resumedBytes = 0;
  let completedChunks = 0;
  const pendingQueue = [];
  for (const chunk of chunks) {
    const p = partFilePath(resolvedStateDir, chunk.index);
    const sz = resumedFromDisk ? await fileSizeIfExists(p) : 0;
    if (sz === chunk.size) {
      chunkBytes[chunk.index] = chunk.size;
      resumedBytes += chunk.size;
      completedChunks += 1;
    } else if (sz > 0 && sz < chunk.size) {
      chunkBytes[chunk.index] = sz;
      resumedBytes += sz;
      pendingQueue.push(chunk);
    } else {
      if (sz > chunk.size) await rm(p, { force: true }).catch(() => {});
      pendingQueue.push(chunk);
    }
  }

  const currentDownloadedBytes = () => {
    let sum = 0;
    for (let i = 0; i < chunkBytes.length; i += 1) sum += chunkBytes[i];
    return Math.min(totalBytes, sum);
  };

  let activeChunkUrl = canReuseProbeUrl ? probe.resolvedUrl : url;
  let chunkUrlEpoch = 0;
  let activeThreads = 0;
  let peakConcurrency = 0;
  let rangeFatalError = null;
  let nextQueueIdx = 0;

  const poolAbort = new AbortController();
  const forwardExternalAbort = () => poolAbort.abort();
  if (signal) {
    if (signal.aborted) {
      throw new RangeDownloadError('aborted', 'Download aborted');
    }
    signal.addEventListener('abort', forwardExternalAbort, { once: true });
  }

  const emitProgress = (mode = 'range') => {
    const downloadedBytes = currentDownloadedBytes();
    onProgress?.({
      downloadedBytes,
      totalBytes,
      percent: totalBytes > 0 ? Math.min(100, Math.round((downloadedBytes / totalBytes) * 1000) / 10) : 0,
      activeThreads,
      resumedBytes,
      mode,
      completedChunks,
      totalChunks: chunks.length,
    });
  };

  emitProgress('range');

  const workerCount = Math.min(safeConcurrency, pendingQueue.length);

  const runWorker = async () => {
    while (!poolAbort.signal.aborted) {
      const idx = nextQueueIdx;
      if (idx >= pendingQueue.length) return;
      nextQueueIdx += 1;
      const chunk = pendingQueue[idx];
      const partPath = partFilePath(resolvedStateDir, chunk.index);

      let chunkDone = false;
      for (let attempt = 0; attempt <= maxChunkRetries; attempt += 1) {
        if (poolAbort.signal.aborted) return;
        const attemptUrl = activeChunkUrl;
        const attemptEpoch = chunkUrlEpoch;
        activeThreads += 1;
        if (activeThreads > peakConcurrency) peakConcurrency = activeThreads;
        try {
          const chunkResult = await streamRangeChunk({
            url: attemptUrl,
            chunk,
            partPath,
            totalBytes,
            expectedEtag: probe.etag,
            headers: headersForTargetUrl(url, attemptUrl, headers),
            timeoutMs,
            maxRedirects,
            allowedHosts,
            allowHttp,
            signal: poolAbort.signal,
            onChunkBytes: totalForChunk => {
              chunkBytes[chunk.index] = Math.max(0, Math.min(chunk.size, totalForChunk));
              emitProgress('range');
            },
          });
          if (
            attemptUrl === url &&
            chunkResult?.resolvedUrl &&
            chunkResult.resolvedUrl !== url &&
            chunkUrlEpoch === attemptEpoch
          ) {
            activeChunkUrl = chunkResult.resolvedUrl;
          }
          chunkBytes[chunk.index] = chunk.size;
          completedChunks += 1;
          emitProgress('range');
          chunkDone = true;
          break;
        } catch (error) {
          if (signal?.aborted) {
            rangeFatalError = rangeFatalError ?? new RangeDownloadError('aborted', 'Download aborted', error);
            poolAbort.abort();
            return;
          }
          if (poolAbort.signal.aborted) return;

          const redirectedDuringRequest = Boolean(error?.resolvedUrl && error.resolvedUrl !== url);
          const expiredRedirect =
            (attemptUrl !== url || redirectedDuringRequest) &&
            error instanceof RangeDownloadError &&
            error.code === 'http_error' &&
            (error.statusCode === 401 || error.statusCode === 403 || error.statusCode === 410);
          if (expiredRedirect) {
            chunkUrlEpoch += 1;
            activeChunkUrl = url;
          }

          const retryable =
            expiredRedirect ||
            (error instanceof RangeDownloadError &&
              (error.code === 'network_error' || error.code === 'http_retryable'));
          if (!retryable || attempt >= maxChunkRetries) {
            rangeFatalError = rangeFatalError ?? error;
            poolAbort.abort();
            return;
          }
          await sleep(retryDelayMs * (attempt + 1), poolAbort.signal).catch(() => {});
        } finally {
          activeThreads = Math.max(0, activeThreads - 1);
        }
      }
      if (!chunkDone) return;
    }
  };

  try {
    if (workerCount > 0) {
      await Promise.allSettled(Array.from({ length: workerCount }, () => runWorker()));
    }
  } finally {
    signal?.removeEventListener('abort', forwardExternalAbort);
  }

  // 3. Handle Range failure: seamless single-stream fallback (while keeping .dlparts until fallback succeeds).
  if (rangeFatalError) {
    if (rangeFatalError instanceof RangeDownloadError && (rangeFatalError.code === 'aborted' || rangeFatalError.code === 'disallowed_url')) {
      throw rangeFatalError;
    }
    if (!fallbackToSingleStream) {
      throw rangeFatalError;
    }
    const reason =
      rangeFatalError instanceof RangeDownloadError && rangeFatalError.code === 'range_ignored'
        ? 'range_ignored'
        : rangeFatalError instanceof RangeDownloadError && rangeFatalError.code === 'range_mismatch'
          ? 'range_mismatch'
          : 'range_chunk_failed';
    // Note: if single-stream also fails (e.g. full network outage), `.dlparts` stays intact on disk for resume!
    return downloadSingleStream({
      url,
      destPath: resolvedDest,
      stateDir: resolvedStateDir,
      expectedSha256: cleanSha,
      expectedSize,
      headers,
      timeoutMs,
      maxRedirects,
      maxRetries: maxSingleRetries,
      retryDelayMs,
      allowedHosts,
      allowHttp,
      signal,
      onProgress,
      fallbackReason: reason,
    });
  }

  // 4. Assemble chunks in order, verify streaming SHA-256 + size, and atomically publish.
  emitProgress('assembling');
  const assembled = await assembleAndVerifyParts({
    chunks,
    stateDir: resolvedStateDir,
    destPath: resolvedDest,
    totalBytes,
    expectedSha256: cleanSha,
    expectedSize,
  });

  onProgress?.({
    downloadedBytes: assembled.totalBytes,
    totalBytes: assembled.totalBytes,
    percent: 100,
    activeThreads: 0,
    resumedBytes,
    mode: 'done',
    completedChunks: chunks.length,
    totalChunks: chunks.length,
  });

  return {
    destPath: resolvedDest,
    sha256: assembled.sha256,
    totalBytes: assembled.totalBytes,
    mode: 'range',
    concurrencyUsed: peakConcurrency || (resumedBytes === totalBytes ? 0 : 1),
    totalChunks: chunks.length,
    resumedBytes,
    downloadedBytes: Math.max(0, assembled.totalBytes - resumedBytes),
    fallbackReason: '',
    resolvedUrl: activeChunkUrl,
  };
}
