import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { mkdir, mkdtemp, open, readdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  DeltaReleaseManifest,
  RangeDownloadError,
  applyDeltaPatch,
  applyDeltaUpdateWithFallback,
  canonicalDeltaManifest,
  createDeltaManifest,
  createDeltaPatch,
  deserializeDeltaPatch,
  downloadFileWithRange,
  planRangeChunks,
  probeRangeSupport,
  serializeDeltaPatch,
  sha256Buffer,
  sha256File,
  validateDeltaManifest,
  verifyDeltaManifestSignature,
} from '../src/delta-update-engine.mjs';
import {
  canonicalManifest, criticalPaths, stageDeltaRuntimeUpdate, stageRuntimeUpdate, STAGING_RUNTIME_FILE,
} from '../src/bundles.mjs';
import { inspectArchive } from '../src/runtime-archive.mjs';
import { createDeterministicTarGz } from '../scripts/lib/deterministic-tar.mjs';
import {
  buildDeltaReleaseArtifacts,
  selectPreviousReleaseRuntimeAsset,
} from '../scripts/build-delta-patch.mjs';

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = path.resolve(desktopRoot, '../../..');

function makeDeterministicPayload(sizeBytes, seed = 17) {
  const buf = Buffer.alloc(sizeBytes);
  let state = seed >>> 0;
  for (let i = 0; i < sizeBytes; i += 1) {
    // Deterministic LCG so bytes are high-entropy and incompressible on their own
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    buf[i] = (state >>> 24) & 0xff;
  }
  return buf;
}

test('createDeltaPatch + applyDeltaPatch reconstructs target exactly with significantly smaller patch size', () => {
  const base = makeDeterministicPayload(128 * 1024, 42);
  // Modify two small slices and insert a header/footer change inside a 128 KB binary artifact
  const target = Buffer.concat([
    base.subarray(0, 16 * 1024),
    Buffer.from('LUCERN-V140-HOTFIX-SECTION-A::2026-12-18'),
    base.subarray(16 * 1024 + 40, 96 * 1024),
    Buffer.from('PATCHED-PAYLOAD-BLOCK-B::DELTA-ENGINE'),
    base.subarray(96 * 1024 + 12),
  ]);

  const patch = createDeltaPatch(base, target);
  assert.ok(patch.compressedSize < target.length * 0.05, `Expected patch (${patch.compressedSize}B) << full (${target.length}B)`);
  assert.ok(patch.stats.copyBytes > base.length * 0.95);

  const rebuilt = applyDeltaPatch(base, patch.compressed, {
    expectedBaseSha256: patch.baseSha256,
    expectedTargetSha256: patch.targetSha256,
  });
  assert.equal(sha256Buffer(rebuilt), sha256Buffer(target));
  assert.ok(rebuilt.equals(target));

  // Verify direct copy/insert op-stream input also works deterministically
  const rebuiltFromOps = applyDeltaPatch(base, [
    { op: 'copy', offset: 0, length: 16 },
    { op: 'insert', data: Buffer.from('XYZ') },
    { op: 'copy', offset: 16, length: 16 },
  ]);
  assert.ok(
    rebuiltFromOps.equals(
      Buffer.concat([base.subarray(0, 16), Buffer.from('XYZ'), base.subarray(16, 32)]),
    ),
  );
});

test('applyDeltaPatch rejects out-of-bounds copy, corrupt gzip, trailing bytes, and SHA-256 mismatch', () => {
  const base = Buffer.from('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789');
  const target = Buffer.from('ABCDE__PATCHED__QRSTUV0123456789');
  const patch = createDeltaPatch(base, target);

  // 1. Out-of-bounds copy
  assert.throws(
    () => applyDeltaPatch(base, [{ op: 'copy', offset: base.length - 2, length: 10 }]),
    err => err.code === 'patch_corrupt',
  );

  // 2. Corrupt compressed bytes
  const corrupted = Buffer.from(patch.compressed);
  corrupted[Math.floor(corrupted.length / 2)] ^= 0xff;
  assert.throws(
    () => applyDeltaPatch(base, corrupted),
    err => err.code === 'patch_corrupt',
  );

  // 3. Trailing garbage in raw serialized stream
  const withTrailing = Buffer.concat([patch.serialized, Buffer.from([0xde, 0xad])]);
  assert.throws(
    () => deserializeDeltaPatch(withTrailing),
    err => err.code === 'patch_corrupt',
  );

  // 4. Tampered expectedTargetSha256
  assert.throws(
    () =>
      applyDeltaPatch(base, patch.compressed, {
        expectedTargetSha256: '0'.repeat(64),
      }),
    err => err.code === 'target_sha256_mismatch',
  );
});

test('applyDeltaUpdateWithFallback succeeds on valid multi-chunk signed delta and preserves currentRuntimeDir', async () => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-delta-ok-'));
  try {
    const currentRuntimeDir = path.join(tempRoot, 'runtimes', 'v1.3.5');
    const stagingDir = path.join(tempRoot, 'staging');
    const targetRuntimeFile = path.join(tempRoot, 'runtimes', 'v1.4.0', 'core.bundle');
    const baseFilePath = path.join(currentRuntimeDir, 'core.bundle');

    const base = makeDeterministicPayload(96 * 1024, 101);
    const target = Buffer.concat([
      base.subarray(0, 40 * 1024),
      Buffer.from('UPGRADED-RUNTIME-V140-CORE'),
      base.subarray(40 * 1024 + 26),
    ]);

    await writeFile(path.join(tempRoot, '.placeholder'), '');
    await import('node:fs/promises').then(fs => fs.mkdir(currentRuntimeDir, { recursive: true }));
    await writeFile(baseFilePath, base);
    const originalBaseSha = await sha256File(baseFilePath);

    const patchResult = createDeltaPatch(base, target);
    const { privateKey, publicKey } = generateKeyPairSync('ed25519');
    const unsignedManifest = createDeltaManifest({
      baseVersion: '1.3.5',
      targetVersion: '1.4.0',
      patchResult,
      chunkSize: 24,
      fullPackageFilename: 'lucern-core-1.4.0.bundle',
    });
    assert.ok(unsignedManifest instanceof DeltaReleaseManifest);
    assert.ok(unsignedManifest.patches.length >= 2);

    const sig = sign(null, Buffer.from(canonicalDeltaManifest(unsignedManifest)), privateKey).toString('base64');
    const signedManifest = validateDeltaManifest({ ...unsignedManifest.toJSON(), signature: sig });

    // Tampered Ed25519 signature must fail closed without touching runtime
    const badSigManifest = validateDeltaManifest({
      ...unsignedManifest.toJSON(),
      signature: Buffer.from('bad-signature').toString('base64'),
    });
    const badSigResult = await applyDeltaUpdateWithFallback({
      manifest: badSigManifest,
      baseFilePath,
      currentRuntimeDir,
      targetFilePath: path.join(tempRoot, 'runtimes', 'v1.4.0-badsig', 'core.bundle'),
      stageDir: stagingDir,
      publicKey,
      patchProvider: async () => patchResult.compressed,
      fullPackageProvider: async () => target,
    });
    assert.equal(badSigResult.ok, false);
    assert.equal(badSigResult.fallbackReason, 'signature_invalid');
    assert.equal(badSigResult.preservedCurrentRuntime, true);

    let fallbackCalled = false;
    const outcome = await applyDeltaUpdateWithFallback({
      manifest: signedManifest,
      baseFilePath,
      currentRuntimeDir,
      targetFilePath: targetRuntimeFile,
      stageDir: stagingDir,
      publicKey,
      patchProvider: async (_chunk, idx) => {
        const start = idx * 24;
        return patchResult.compressed.subarray(start, Math.min(patchResult.compressed.length, start + 24));
      },
      fullPackageProvider: async () => {
        fallbackCalled = true;
        return target;
      },
    });

    assert.equal(outcome.ok, true);
    assert.equal(outcome.mode, 'delta');
    assert.equal(outcome.fallbackUsed, false);
    assert.equal(fallbackCalled, false);
    assert.equal(await sha256File(targetRuntimeFile), sha256Buffer(target));
    // Current runtime directory remains completely intact
    assert.equal(await sha256File(baseFilePath), originalBaseSha);
  } finally {
    await rm(tempRoot, { recursive: true, force: true });
  }
});

test('applyDeltaUpdateWithFallback automatically falls back to full package on corrupt patch or tampered target SHA-256', async () => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-delta-fb-'));
  try {
    const currentRuntimeDir = path.join(tempRoot, 'runtimes', 'v1.3.5');
    const targetRuntimeFile = path.join(tempRoot, 'runtimes', 'v1.4.0', 'core.bundle');
    const baseFilePath = path.join(currentRuntimeDir, 'core.bundle');

    const base = makeDeterministicPayload(64 * 1024, 7);
    const target = Buffer.concat([
      base.subarray(0, 20 * 1024),
      Buffer.from('DELTA-FALLBACK-TARGET-V140'),
      base.subarray(20 * 1024 + 26),
    ]);

    await import('node:fs/promises').then(fs => fs.mkdir(currentRuntimeDir, { recursive: true }));
    await writeFile(baseFilePath, base);
    const originalBaseSha = await sha256File(baseFilePath);

    const patchResult = createDeltaPatch(base, target);
    const manifest = createDeltaManifest({
      baseVersion: '1.3.5',
      targetVersion: '1.4.0',
      patchResult,
      fullPackageUrl: 'https://releases.lucern.cc/1.4.0/core.bundle',
    });

    // Case 1: Corrupt patch bytes -> intercepted by patch SHA-256 -> automatic full fallback
    const tamperedPatch = Buffer.from(patchResult.compressed);
    tamperedPatch[0] ^= 0x55;
    const res1 = await applyDeltaUpdateWithFallback({
      manifest,
      baseFilePath,
      currentRuntimeDir,
      targetFilePath: targetRuntimeFile,
      patchProvider: async () => tamperedPatch,
      fullPackageProvider: async () => target,
    });
    assert.equal(res1.ok, true);
    assert.equal(res1.mode, 'full_fallback');
    assert.equal(res1.fallbackUsed, true);
    assert.equal(res1.fallbackReason, 'patch_sha256_mismatch');
    assert.equal(res1.preservedCurrentRuntime, true);
    assert.equal(await sha256File(targetRuntimeFile), sha256Buffer(target));
    assert.equal(await sha256File(baseFilePath), originalBaseSha);

    // Case 2: Valid patch SHA-256 for a WRONG target buffer -> intercepted by target SHA-256 -> automatic full fallback
    const wrongTarget = Buffer.concat([Buffer.from('EVIL-TAMPERED-'), target.subarray(14)]);
    const wrongPatch = createDeltaPatch(base, wrongTarget);
    const mismatchedManifest = new DeltaReleaseManifest({
      ...manifest.toJSON(),
      patches: [
        {
          id: 'tampered-patch-valid-chunk-hash',
          index: 0,
          sha256: wrongPatch.patchSha256,
          compressedSize: wrongPatch.compressedSize,
          uncompressedSize: wrongPatch.uncompressedSize,
          encoding: 'gzip',
        },
      ],
    });
    const targetFile2 = path.join(tempRoot, 'runtimes', 'v1.4.0-b', 'core.bundle');
    const res2 = await applyDeltaUpdateWithFallback({
      manifest: mismatchedManifest,
      baseFilePath,
      currentRuntimeDir,
      targetFilePath: targetFile2,
      patchProvider: async () => wrongPatch.compressed,
      fullPackageProvider: async () => target,
    });
    assert.equal(res2.ok, true);
    assert.equal(res2.mode, 'full_fallback');
    assert.equal(res2.fallbackReason, 'target_sha256_mismatch');
    assert.equal(await sha256File(targetFile2), sha256Buffer(target));

    // Case 3: Both delta AND full package tampered -> fails safely, no target file published, currentRuntimeDir untouched
    const targetFile3 = path.join(tempRoot, 'runtimes', 'v1.4.0-c', 'core.bundle');
    const res3 = await applyDeltaUpdateWithFallback({
      manifest,
      baseFilePath,
      currentRuntimeDir,
      targetFilePath: targetFile3,
      patchProvider: async () => tamperedPatch,
      fullPackageProvider: async () => Buffer.from('corrupt-full-package'),
    });
    assert.equal(res3.ok, false);
    assert.equal(res3.mode, 'failed');
    assert.equal(res3.preservedCurrentRuntime, true);
    await assert.rejects(() => readFile(targetFile3));
    assert.equal(await sha256File(baseFilePath), originalBaseSha);

    // Case 4: Guard against overwriting currentRuntimeDir
    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath,
          currentRuntimeDir,
          targetFilePath: path.join(currentRuntimeDir, 'core.bundle'),
          patchProvider: async () => patchResult.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );
  } finally {
    await rm(tempRoot, { recursive: true, force: true });
  }
});

test('serializeDeltaPatch + applyDeltaPatch handles empty buffers cleanly', () => {
  const empty = Buffer.alloc(0);
  const patch = createDeltaPatch(empty, empty);
  const rebuilt = applyDeltaPatch(empty, patch.compressed, {
    expectedBaseSha256: sha256Buffer(empty),
    expectedTargetSha256: sha256Buffer(empty),
  });
  assert.equal(rebuilt.length, 0);

  const raw = serializeDeltaPatch([], { baseSize: 0, targetSize: 0 });
  const parsed = deserializeDeltaPatch(raw);
  assert.deepEqual(parsed, { baseSize: 0, targetSize: 0, ops: [] });
});

test('security hardening: case-insensitive runtime protection, nested canonical signatures, zip-bomb & manifest checks', async () => {
  const { gzipSync } = await import('node:zlib');
  const { verifyDeltaManifestSignature } = await import('../src/delta-update-engine.mjs');
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-delta-sec-'));
  try {
    const rtDir = path.join(tempRoot, 'ActiveRuntime');
    await import('node:fs/promises').then(fs => fs.mkdir(rtDir, { recursive: true }));
    const baseFile = path.join(rtDir, 'core.bundle');
    const base = makeDeterministicPayload(16 * 1024, 55);
    const target = Buffer.concat([base.subarray(0, 8192), Buffer.from('SEC-PATCH'), base.subarray(8201)]);
    await writeFile(baseFile, base);

    // 1. NaN / invalid options in createDeltaPatch must sanitize cleanly without hanging
    const patch = createDeltaPatch(base, target, { blockSize: Number.NaN, keyWidth: Number.NaN, maxChain: -5 });
    assert.ok(applyDeltaPatch(base, patch.compressed).equals(target));

    const manifest = createDeltaManifest({
      baseVersion: '1.3.5',
      targetVersion: '1.4.0',
      patchResult: patch,
      fullPackageUrl: 'https://releases.lucern.cc/1.4.0/core.bundle',
    });

    // 2. Recursive canonical signature stays valid even when nested keys are reordered
    const { privateKey, publicKey } = generateKeyPairSync('ed25519');
    const sig = sign(null, Buffer.from(canonicalDeltaManifest(manifest)), privateKey).toString('base64');
    const reordered = {
      ...manifest.toJSON(),
      fullPackage: {
        url: manifest.fullPackage.url,
        size: manifest.fullPackage.size,
        sha256: manifest.fullPackage.sha256,
      },
      signature: sig,
    };
    assert.equal(verifyDeltaManifestSignature(reordered, publicKey), true);

    // 3. Duplicate patch indices and mixed encodings rejected
    assert.throws(
      () =>
        validateDeltaManifest({
          ...manifest.toJSON(),
          patches: [manifest.patches[0], { ...manifest.patches[0], id: 'dup' }],
        }),
      err => err.code === 'manifest_invalid',
    );
    assert.throws(
      () =>
        validateDeltaManifest({
          ...manifest.toJSON(),
          patches: [
            { ...manifest.patches[0], index: 0, encoding: 'gzip' },
            { ...manifest.patches[0], id: 'p1', index: 1, encoding: 'raw' },
          ],
        }),
      err => err.code === 'manifest_invalid',
    );

    // 4. Zero-length OP_INSERT bomb and forged opCount=0xFFFFFFFF rejected immediately
    const bombOps = 50000;
    const bombRaw = Buffer.alloc(18 + bombOps * 5);
    Buffer.from('LDLT01', 'ascii').copy(bombRaw, 0);
    bombRaw.writeUInt32BE(0, 6);
    bombRaw.writeUInt32BE(0, 10);
    bombRaw.writeUInt32BE(bombOps, 14);
    for (let i = 0; i < bombOps; i += 1) {
      bombRaw.writeUInt8(0x02, 18 + i * 5);
      bombRaw.writeUInt32BE(0, 18 + i * 5 + 1);
    }
    assert.throws(
      () => deserializeDeltaPatch(gzipSync(bombRaw)),
      err => err.code === 'patch_corrupt',
    );

    const forgedHeader = Buffer.alloc(24);
    Buffer.from('LDLT01', 'ascii').copy(forgedHeader, 0);
    forgedHeader.writeUInt32BE(0, 6);
    forgedHeader.writeUInt32BE(0, 10);
    forgedHeader.writeUInt32BE(0xffffffff, 14);
    assert.throws(
      () => deserializeDeltaPatch(forgedHeader),
      err => err.code === 'patch_corrupt',
    );

    // 5. Case-variant runtime dir overwrite (Windows), baseFilePath in-place overwrite, and stageDir inside runtime dir
    const targetCaseVariant =
      process.platform === 'win32'
        ? path.join(rtDir.toLowerCase(), 'core.bundle')
        : path.join(rtDir, 'core.bundle');
    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath: baseFile,
          currentRuntimeDir: rtDir,
          targetFilePath: targetCaseVariant,
          patchProvider: async () => patch.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );

    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath: baseFile,
          targetFilePath: baseFile,
          patchProvider: async () => patch.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );

    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath: baseFile,
          currentRuntimeDir: rtDir,
          stageDir: path.join(rtDir, 'staging-inside-runtime'),
          targetFilePath: path.join(tempRoot, 'next', 'core.bundle'),
          patchProvider: async () => patch.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );

    // 6. Child filenames starting with ".." inside currentRuntimeDir must NOT bypass runtime protection
    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath: baseFile,
          currentRuntimeDir: rtDir,
          targetFilePath: path.join(rtDir, '..evil.bundle'),
          patchProvider: async () => patch.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );
    await assert.rejects(
      () =>
        applyDeltaUpdateWithFallback({
          manifest,
          baseFilePath: baseFile,
          currentRuntimeDir: rtDir,
          stageDir: path.join(rtDir, '..stage'),
          targetFilePath: path.join(tempRoot, 'next', 'core.bundle'),
          patchProvider: async () => patch.compressed,
          fullPackageProvider: async () => target,
        }),
      err => err.code === 'runtime_protection_violation',
    );

    // 7. Invalid insert data, fractional chunkSize, and malformed publicKey fail with typed DeltaUpdateError
    assert.throws(
      () => applyDeltaPatch(base, [{ op: 'insert', data: 12345 }]),
      err => err.name === 'DeltaUpdateError' && err.code === 'patch_corrupt',
    );
    assert.throws(
      () =>
        createDeltaManifest({
          baseVersion: '1.3.5',
          targetVersion: '1.4.0',
          patchResult: patch,
          chunkSize: 0.4,
        }),
      err => err.name === 'DeltaUpdateError' && err.code === 'manifest_invalid',
    );
    assert.throws(
      () => verifyDeltaManifestSignature(reordered, 'not-a-valid-pem-key'),
      err => err.name === 'DeltaUpdateError' && err.code === 'signature_invalid',
    );
  } finally {
    await rm(tempRoot, { recursive: true, force: true });
  }
});

async function startTestHttpServer(handler) {
  const server = http.createServer(handler);
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const addr = server.address();
  return {
    server,
    baseUrl: `http://127.0.0.1:${addr.port}`,
    close: () => new Promise(resolve => server.close(() => resolve())),
  };
}

function parseRangeHeader(header, totalLen) {
  const match = /^bytes=(\d+)-(\d*)$/i.exec(String(header || '').trim());
  if (!match) return null;
  const start = Number(match[1]);
  const end = match[2] === '' ? totalLen - 1 : Math.min(totalLen - 1, Number(match[2]));
  if (start < 0 || start >= totalLen || end < start) return null;
  return { start, end };
}

test('downloadFileWithRange performs 4–6 concurrent HTTP Range chunk downloads, reassembles exact bytes, and verifies SHA-256', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-range-concurrent-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const payload = makeDeterministicPayload(512 * 1024, 2026);
  const expectedSha = sha256Buffer(payload);
  let inFlight = 0;
  let maxConcurrent = 0;
  const rangeRequests = [];

  const srv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': 'bytes',
        'Content-Length': String(payload.length),
        ETag: '"lucern-v142-test"',
      });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, payload.length);
    if (!parsed) {
      res.writeHead(200, { 'Content-Length': String(payload.length), ETag: '"lucern-v142-test"' });
      res.end(payload);
      return;
    }
    inFlight += 1;
    if (inFlight > maxConcurrent) maxConcurrent = inFlight;
    rangeRequests.push(parsed);
    const slice = payload.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
      'Content-Length': String(slice.length),
      ETag: '"lucern-v142-test"',
    });
    // Hold open briefly so concurrent Range workers demonstrably overlap in flight.
    setTimeout(() => {
      inFlight -= 1;
      res.end(slice);
    }, 35);
  });
  t.after(() => srv.close());

  const progressModes = new Set();
  const destPath = path.join(tempRoot, 'runtime-update.tar.gz');
  const result = await downloadFileWithRange({
    url: `${srv.baseUrl}/open-deeptutor-core-1.4.2-x64.tar.gz`,
    destPath,
    expectedSha256: expectedSha,
    expectedSize: payload.length,
    concurrency: 6,
    minChunkBytes: 32 * 1024,
    minRangeFileSize: 64 * 1024,
    onProgress: p => progressModes.add(p.mode),
  });

  assert.equal(result.mode, 'range');
  assert.equal(result.totalChunks, 6);
  assert.equal(result.sha256, expectedSha);
  assert.equal(result.totalBytes, payload.length);
  assert.equal(result.resumedBytes, 0);
  assert.ok(maxConcurrent >= 4, `Expected >= 4 concurrent Range connections, observed ${maxConcurrent}`);
  assert.equal(rangeRequests.length, 6);
  assert.ok(progressModes.has('probing') && progressModes.has('range') && progressModes.has('assembling') && progressModes.has('done'));
  assert.ok((await readFile(destPath)).equals(payload));
  await assert.rejects(() => stat(`${destPath}.dlparts`), 'Temp .dlparts dir must be removed after publish');

  // Verify planRangeChunks covers exact byte range [0, total-1] with no gaps or overlaps
  const plan200M = planRangeChunks(200 * 1024 * 1024, { concurrency: 6 });
  assert.ok(plan200M.length >= 6);
  assert.equal(plan200M[0].start, 0);
  assert.equal(plan200M[plan200M.length - 1].end, 200 * 1024 * 1024 - 1);
  assert.equal(plan200M.reduce((sum, c) => sum + c.size, 0), 200 * 1024 * 1024);
});

test('downloadFileWithRange persists partial chunks on network disconnect and resumes without re-downloading completed chunks', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-range-resume-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const payload = makeDeterministicPayload(384 * 1024, 991); // 6 x 64 KiB chunks
  const expectedSha = sha256Buffer(payload);
  let outageActive = true;
  let disconnectTriggered = false;
  const disconnectWaiters = [];
  const waitUntilDisconnect = () =>
    disconnectTriggered
      ? Promise.resolve()
      : new Promise(resolve => disconnectWaiters.push(resolve));
  const triggerDisconnect = () => {
    if (disconnectTriggered) return;
    disconnectTriggered = true;
    while (disconnectWaiters.length) disconnectWaiters.shift()();
  };
  const phase2Ranges = [];

  const srv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': 'bytes',
        'Content-Length': String(payload.length),
        ETag: '"resume-etag-v1"',
      });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, payload.length);
    if (!parsed) {
      if (outageActive) {
        req.socket.destroy();
        return;
      }
      res.writeHead(200, { 'Content-Length': String(payload.length), ETag: '"resume-etag-v1"' });
      res.end(payload);
      return;
    }

    if (outageActive) {
      // Allow chunks 0, 1, 2 (first 192 KiB) to finish cleanly.
      if (parsed.start < 192 * 1024) {
        const slice = payload.subarray(parsed.start, parsed.end + 1);
        res.writeHead(206, {
          'Accept-Ranges': 'bytes',
          'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
          'Content-Length': String(slice.length),
          ETag: '"resume-etag-v1"',
        });
        res.end(slice);
        return;
      }
      // Partially write 16 KiB of chunk 3 then sever TCP socket once client commits chunks 0..2 + 16 KiB!
      if (parsed.start === 192 * 1024) {
        const fullSlice = payload.subarray(parsed.start, parsed.end + 1);
        res.writeHead(206, {
          'Accept-Ranges': 'bytes',
          'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
          'Content-Length': String(fullSlice.length),
          ETag: '"resume-etag-v1"',
        });
        res.write(fullSlice.subarray(0, 16 * 1024), () => {
          void waitUntilDisconnect().then(() => req.socket.destroy());
        });
        return;
      }
      // Chunks 4 & 5 drop as soon as the simulated outage hits
      void waitUntilDisconnect().then(() => req.socket.destroy());
      return;
    }

    phase2Ranges.push(parsed);
    const slice = payload.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
      'Content-Length': String(slice.length),
      ETag: '"resume-etag-v1"',
    });
    res.end(slice);
  });
  t.after(() => srv.close());

  const destPath = path.join(tempRoot, 'resumed-core.tar.gz');
  const dlOpts = {
    url: `${srv.baseUrl}/core.tar.gz`,
    destPath,
    expectedSha256: expectedSha,
    concurrency: 6,
    minChunkBytes: 32 * 1024,
    minRangeFileSize: 64 * 1024,
    maxChunkRetries: 0,
    maxSingleRetries: 0,
    retryDelayMs: 5,
    resume: true,
  };

  // Phase 1: fails due to full network outage right after chunks 0..2 finish and 16 KiB of chunk 3 arrive
  await assert.rejects(
    () =>
      downloadFileWithRange({
        ...dlOpts,
        onProgress: p => {
          if (p.completedChunks >= 3 && p.downloadedBytes >= 192 * 1024 + 16 * 1024) {
            triggerDisconnect();
          }
        },
      }),
    err => err instanceof RangeDownloadError,
  );
  await assert.rejects(() => stat(destPath), 'Incomplete download must not publish destPath');
  assert.ok((await stat(`${destPath}.dlparts`)).isDirectory(), '.dlparts must survive network drop for resume');
  const chunk3Persisted = (await stat(path.join(`${destPath}.dlparts`, 'part-0003.bin'))).size;
  assert.equal(chunk3Persisted, 16 * 1024, 'Expected exact 16 KiB persisted for partial chunk #3');

  // Phase 2: network recovers -> resumes from disk, skipping chunks 0..2 and continuing chunk 3 mid-offset
  outageActive = false;
  const resumed = await downloadFileWithRange(dlOpts);
  assert.equal(resumed.mode, 'range');
  assert.equal(resumed.sha256, expectedSha);
  assert.equal(resumed.resumedBytes, 192 * 1024 + 16 * 1024);
  assert.equal(resumed.downloadedBytes, payload.length - (192 * 1024 + 16 * 1024));
  for (const r of phase2Ranges) {
    assert.ok(r.start >= 192 * 1024, `Already-completed range ${r.start}-${r.end} must NOT be re-requested`);
  }
  assert.ok(
    phase2Ranges.some(r => r.start === 192 * 1024 + 16 * 1024 && r.end === 256 * 1024 - 1),
    `Expected partial chunk #3 to resume at exact mid-offset ${192 * 1024 + 16 * 1024}`,
  );
  assert.ok((await readFile(destPath)).equals(payload));
  await assert.rejects(() => stat(`${destPath}.dlparts`));
});

test('downloadFileWithRange seamlessly falls back to single-stream on 200 OK Range-ignored, Accept-Ranges: none, and mid-transfer Range failures', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-range-fallback-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const payload = makeDeterministicPayload(256 * 1024, 777);
  const expectedSha = sha256Buffer(payload);

  // Mode A: Advertises Accept-Ranges: bytes on HEAD, then ignores Range and sends 200 OK on GET
  // Mode B: Rejects HEAD (405) and returns 200 OK on Range: bytes=0-0 probe
  // Mode C: Explicitly sends Accept-Ranges: none on HEAD
  // Mode D: Serves 206 for first Range chunk, returns 500 for other Range chunks, while non-Range GET succeeds
  let mode = 'ignore_200_after_head';
  const srv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      if (mode === 'head_405_get_200') {
        res.writeHead(405);
        res.end();
        return;
      }
      res.writeHead(200, {
        'Accept-Ranges': mode === 'accept_ranges_none' ? 'none' : 'bytes',
        'Content-Length': String(payload.length),
      });
      res.end();
      return;
    }

    if (mode === 'ignore_200_after_head' || mode === 'head_405_get_200' || mode === 'accept_ranges_none') {
      res.writeHead(200, { 'Content-Length': String(payload.length) });
      res.end(payload);
      return;
    }

    // Mode D: mid-transfer Range failure
    const parsed = parseRangeHeader(req.headers.range, payload.length);
    if (parsed) {
      if (parsed.start === 0) {
        const slice = payload.subarray(parsed.start, parsed.end + 1);
        res.writeHead(206, {
          'Accept-Ranges': 'bytes',
          'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
          'Content-Length': String(slice.length),
        });
        res.end(slice);
        return;
      }
      res.writeHead(500);
      res.end('range broken');
      return;
    }
    res.writeHead(200, { 'Content-Length': String(payload.length) });
    res.end(payload);
  });
  t.after(() => srv.close());

  const cases = [
    ['ignore_200_after_head', 'range_ignored'],
    ['head_405_get_200', 'range_ignored'],
    ['accept_ranges_none', 'accept_ranges_none'],
    ['mid_transfer_range_500', 'range_chunk_failed'],
  ];

  for (const [serverMode, expectedReason] of cases) {
    mode = serverMode;
    const dest = path.join(tempRoot, `${serverMode}.bin`);
    const res = await downloadFileWithRange({
      url: `${srv.baseUrl}/file-${serverMode}.bin`,
      destPath: dest,
      expectedSha256: expectedSha,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
      maxChunkRetries: 0,
      retryDelayMs: 5,
    });
    assert.equal(res.mode, 'single', `Mode ${serverMode} should fall back to single-stream`);
    assert.equal(res.fallbackReason, expectedReason);
    assert.equal(res.sha256, expectedSha);
    assert.ok((await readFile(dest)).equals(payload));
    await assert.rejects(() => stat(`${dest}.dlparts`), `${serverMode} must clean temp .dlparts`);
  }
});

test('downloadFileWithRange rejects corrupted bytes on SHA-256 mismatch, cleans temp state, and enforces allowedHosts', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-range-corrupt-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const goodPayload = makeDeterministicPayload(256 * 1024, 333);
  const expectedSha = sha256Buffer(goodPayload);
  const corruptPayload = Buffer.from(goodPayload);
  corruptPayload[150 * 1024] ^= 0x01; // 1-bit flip inside chunk #2/#3

  let supportRange = true;
  const srv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': supportRange ? 'bytes' : 'none',
        'Content-Length': String(corruptPayload.length),
      });
      res.end();
      return;
    }
    const parsed = supportRange ? parseRangeHeader(req.headers.range, corruptPayload.length) : null;
    if (parsed) {
      const slice = corruptPayload.subarray(parsed.start, parsed.end + 1);
      res.writeHead(206, {
        'Accept-Ranges': 'bytes',
        'Content-Range': `bytes ${parsed.start}-${parsed.end}/${corruptPayload.length}`,
        'Content-Length': String(slice.length),
      });
      res.end(slice);
      return;
    }
    res.writeHead(200, { 'Content-Length': String(corruptPayload.length) });
    res.end(corruptPayload);
  });
  t.after(() => srv.close());

  // 1. Range path catches 1-bit corruption and leaves pre-existing destPath untouched
  const destRange = path.join(tempRoot, 'existing-range.bin');
  await writeFile(destRange, 'ORIGINAL-SAFE-FILE', 'utf8');
  await assert.rejects(
    () =>
      downloadFileWithRange({
        url: `${srv.baseUrl}/corrupt-range.bin`,
        destPath: destRange,
        expectedSha256: expectedSha,
        concurrency: 4,
        minChunkBytes: 32 * 1024,
        minRangeFileSize: 64 * 1024,
      }),
    err => err instanceof RangeDownloadError && err.code === 'sha256_mismatch',
  );
  assert.equal(await readFile(destRange, 'utf8'), 'ORIGINAL-SAFE-FILE');
  await assert.rejects(() => stat(`${destRange}.dlparts`), 'Corrupt .dlparts must be deleted');

  // 2. Single-stream path also catches 1-bit corruption and leaves destPath absent
  supportRange = false;
  const destSingle = path.join(tempRoot, 'corrupt-single.bin');
  await assert.rejects(
    () =>
      downloadFileWithRange({
        url: `${srv.baseUrl}/corrupt-single.bin`,
        destPath: destSingle,
        expectedSha256: expectedSha,
      }),
    err => err instanceof RangeDownloadError && err.code === 'sha256_mismatch',
  );
  await assert.rejects(() => stat(destSingle));

  // 3. Host & protocol allowlist enforcement
  await assert.rejects(
    () =>
      downloadFileWithRange({
        url: `${srv.baseUrl}/corrupt-single.bin`,
        destPath: destSingle,
        allowHttp: false,
        allowedHosts: ['releases.lucern.cc'],
      }),
    err => err instanceof RangeDownloadError && err.code === 'disallowed_url',
  );
  await assert.rejects(
    () =>
      probeRangeSupport('https://evil.example.com/payload.delta', {
        allowHttp: false,
        allowedHosts: ['releases.lucern.cc', 'github.com'],
      }),
    err => err instanceof RangeDownloadError && err.code === 'disallowed_url',
  );
});

test('applyDeltaUpdateWithFallback integrates Range downloader over HTTP for both delta success and corrupt-delta full fallback', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-delta-http-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const base = makeDeterministicPayload(320 * 1024, 515);
  const target = Buffer.concat([
    base.subarray(0, 120 * 1024),
    makeDeterministicPayload(48 * 1024, 999),
    base.subarray(168 * 1024),
  ]);
  const patchResult = createDeltaPatch(base, target);
  assert.ok(patchResult.compressedSize > 32 * 1024, 'Patch should be large enough to exercise multi-chunk Range');

  let corruptDeltaOnServer = false;
  const rangeHits = [];
  const srv = await startTestHttpServer((req, res) => {
    const isDelta = req.url.endsWith('.delta');
    const source = isDelta
      ? (corruptDeltaOnServer ? Buffer.concat([Buffer.from([patchResult.compressed[0] ^ 0xff]), patchResult.compressed.subarray(1)]) : patchResult.compressed)
      : target;
    if (req.method === 'HEAD') {
      res.writeHead(200, { 'Accept-Ranges': 'bytes', 'Content-Length': String(source.length) });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, source.length);
    if (parsed) {
      rangeHits.push(req.url);
      const slice = source.subarray(parsed.start, parsed.end + 1);
      res.writeHead(206, {
        'Accept-Ranges': 'bytes',
        'Content-Range': `bytes ${parsed.start}-${parsed.end}/${source.length}`,
        'Content-Length': String(slice.length),
      });
      res.end(slice);
      return;
    }
    res.writeHead(200, { 'Content-Length': String(source.length) });
    res.end(source);
  });
  t.after(() => srv.close());

  const currentRuntimeDir = path.join(tempRoot, 'runtimes', 'v1.4.2');
  await mkdir(currentRuntimeDir, { recursive: true });
  const baseFilePath = path.join(currentRuntimeDir, 'core.tar.gz');
  await writeFile(baseFilePath, base);

  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const unsignedManifest = createDeltaManifest({
    baseVersion: '1.4.2',
    targetVersion: '1.4.3',
    patchResult,
    patchUrl: `${srv.baseUrl}/Lucern-Delta-v1.4.2-to-v1.4.3-windows-x64.delta`,
    fullPackageUrl: `${srv.baseUrl}/open-deeptutor-core-1.4.3-x64.tar.gz`,
    fullPackageFilename: 'open-deeptutor-core-1.4.3-x64.tar.gz',
  });
  const sig = sign(null, Buffer.from(canonicalDeltaManifest(unsignedManifest)), privateKey).toString('base64');
  const signedManifest = validateDeltaManifest({ ...unsignedManifest.toJSON(), signature: sig });

  // 1. Happy path: Range-downloads .delta, verifies signature + SHA-256, reconstructs target
  const targetA = path.join(tempRoot, 'downloads', 'core-1.4.3-delta.tar.gz');
  const okDelta = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath,
    currentRuntimeDir,
    targetFilePath: targetA,
    stageDir: path.join(tempRoot, 'stage-a'),
    publicKey,
    downloadOptions: {
      concurrency: 4,
      minChunkBytes: 8 * 1024,
      minRangeFileSize: 16 * 1024,
      allowHttp: true,
    },
  });
  assert.equal(okDelta.ok, true);
  assert.equal(okDelta.mode, 'delta');
  assert.equal(okDelta.fallbackUsed, false);
  assert.equal(await sha256File(targetA), sha256Buffer(target));
  assert.ok(rangeHits.some(u => u.endsWith('.delta')));

  // 2. Corrupt .delta on server -> Range SHA-256 catches it -> automatic Range full-package fallback succeeds
  corruptDeltaOnServer = true;
  const targetB = path.join(tempRoot, 'downloads', 'core-1.4.3-fallback.tar.gz');
  const okFallback = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath,
    currentRuntimeDir,
    targetFilePath: targetB,
    stageDir: path.join(tempRoot, 'stage-b'),
    publicKey,
    downloadOptions: {
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
      allowHttp: true,
    },
  });
  assert.equal(okFallback.ok, true);
  assert.equal(okFallback.mode, 'full_fallback');
  assert.equal(okFallback.fallbackUsed, true);
  assert.equal(okFallback.fallbackReason, 'patch_sha256_mismatch');
  assert.equal(await sha256File(targetB), sha256Buffer(target));
  assert.ok(rangeHits.some(u => u.endsWith('.tar.gz')));
});

test('deterministic multi-member .tar.gz achieves <20% .delta patch ratio and extracts cleanly via inspectArchive', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-multimember-delta-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const seedTree = async (dir, versionTag) => {
    await mkdir(path.join(dir, 'python', 'Lib', 'site-packages'), { recursive: true });
    await mkdir(path.join(dir, 'web', 'node_modules', 'next'), { recursive: true });
    await mkdir(path.join(dir, 'core', 'deeptutor', 'api'), { recursive: true });
    await mkdir(path.join(dir, 'core', 'deeptutor_cli'), { recursive: true });

    // Stable ~1.4 MiB binary runtime payload (unchanged across minor versions)
    await writeFile(path.join(dir, 'python', 'python.exe'), makeDeterministicPayload(512 * 1024, 11));
    await writeFile(path.join(dir, 'python', 'Lib', 'site-packages', 'native.pyd'), makeDeterministicPayload(768 * 1024, 22));
    await writeFile(path.join(dir, 'web', 'node_modules', 'next', 'bundle.bin'), makeDeterministicPayload(256 * 1024, 33));
    await writeFile(path.join(dir, 'core', 'deeptutor_cli', 'main.py'), 'print("cli")\n', 'utf8');

    // Volatile app layer (~10% changed per release)
    await writeFile(
      path.join(dir, 'core', 'deeptutor', 'api', 'main.py'),
      `# release ${versionTag}\n` + makeDeterministicPayload(96 * 1024, versionTag === '1.4.2' ? 401 : 402).toString('base64'),
      'utf8',
    );
    await writeFile(path.join(dir, 'core', 'deeptutor', '__version__.py'), `__version__ = "${versionTag}"\n`, 'utf8');
    await writeFile(path.join(dir, 'web', 'server.js'), `console.log("${versionTag}");\n`, 'utf8');
    await writeFile(path.join(dir, 'BUILD_COMMIT'), `${versionTag}-commit\n`, 'utf8');
  };

  const dirPrev = path.join(tempRoot, 'rt-1.4.2');
  const dirCurr = path.join(tempRoot, 'rt-1.4.3');
  await seedTree(dirPrev, '1.4.2');
  await seedTree(dirCurr, '1.4.3');

  const prevTarGz = path.join(tempRoot, 'open-deeptutor-core-1.4.2-aaa111111-x64.tar.gz');
  const currTarGz = path.join(tempRoot, 'open-deeptutor-core-1.4.3-bbb222222-x64.tar.gz');
  const currTarGzRepeat = path.join(tempRoot, 'open-deeptutor-core-1.4.3-repeat-x64.tar.gz');

  const prevMeta = await createDeterministicTarGz({ sourceDir: dirPrev, outFile: prevTarGz, memberBytes: 128 * 1024 });
  const currMeta = await createDeterministicTarGz({ sourceDir: dirCurr, outFile: currTarGz, memberBytes: 128 * 1024 });
  const repeatMeta = await createDeterministicTarGz({ sourceDir: dirCurr, outFile: currTarGzRepeat, memberBytes: 128 * 1024 });

  assert.equal(currMeta.sha256, repeatMeta.sha256, 'Deterministic multi-member .tar.gz must be bit-for-bit reproducible');
  assert.ok(currMeta.members >= 4, `Expected multiple independent gzip members, got ${currMeta.members}`);

  const prevBuf = await readFile(prevTarGz);
  const currBuf = await readFile(currTarGz);
  const patch = createDeltaPatch(prevBuf, currBuf);
  const ratio = patch.compressedSize / currBuf.length;
  assert.ok(
    ratio < 0.20,
    `Expected multi-member .tar.gz delta ratio < 20%, got ${(ratio * 100).toFixed(2)}% (${patch.compressedSize}B / ${currBuf.length}B)`,
  );

  // Reconstruct v1.4.3 archive from v1.4.2 + .delta and verify extraction via production inspectArchive()
  const rebuiltPath = path.join(tempRoot, 'rebuilt-1.4.3.tar.gz');
  const rebuiltBuf = applyDeltaPatch(prevBuf, patch.compressed, {
    expectedBaseSha256: prevMeta.sha256,
    expectedTargetSha256: currMeta.sha256,
  });
  await writeFile(rebuiltPath, rebuiltBuf);

  const extractDir = path.join(tempRoot, 'extracted-1.4.3');
  const handle = await open(rebuiltPath, 'r');
  try {
    const digests = await inspectArchive(
      handle,
      currMeta.sha256,
      extractDir,
      ['python/python.exe', 'core/deeptutor_cli/main.py', 'web/server.js'],
    );
    assert.equal(digests['web/server.js'], sha256Buffer(Buffer.from('console.log("1.4.3");\n', 'utf8')));
  } finally {
    await handle.close();
  }
  assert.equal(
    await readFile(path.join(extractDir, 'core', 'deeptutor', '__version__.py'), 'utf8'),
    '__version__ = "1.4.3"\n',
  );
  assert.equal(
    await sha256File(path.join(extractDir, 'python', 'python.exe')),
    await sha256File(path.join(dirPrev, 'python', 'python.exe')),
  );
});

test('CI build-delta-patch pipeline selects previous official release, signs .delta.json, degrades cleanly, and matches workflow wiring', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-ci-delta-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  // 1. Previous official release selector skips drafts, prereleases, current tag, newer tags, and missing x64 runtime
  const selected = selectPreviousReleaseRuntimeAsset(
    [
      { tag_name: 'v1.4.3', draft: true, prerelease: false, assets: [{ name: 'open-deeptutor-core-1.4.3-x64.tar.gz', size: 100 }] },
      { tag_name: 'v1.4.2', draft: false, prerelease: false, assets: [{ name: 'open-deeptutor-core-1.4.2-x64.tar.gz', size: 100 }] },
      { tag_name: 'v1.5.0', draft: false, prerelease: false, assets: [{ name: 'open-deeptutor-core-1.5.0-x64.tar.gz', size: 100 }] },
      { tag_name: 'v1.4.1-rc1', draft: false, prerelease: true, assets: [{ name: 'open-deeptutor-core-1.4.1-x64.tar.gz', size: 100 }] },
      { tag_name: 'v1.4.1', draft: false, prerelease: false, assets: [{ name: 'Lucern-Windows-v1.4.1-Setup.exe', size: 100 }] },
      { tag_name: 'v1.4.0', draft: false, prerelease: false, assets: [{ name: 'open-deeptutor-core-1.4.0-abc123456-x64.tar.gz', size: 200_000_000, state: 'uploaded' }] },
      { tag_name: 'v1.3.9', draft: false, prerelease: false, assets: [{ name: 'open-deeptutor-core-1.3.9-def123456-x64.tar.gz', size: 190_000_000, state: 'uploaded' }] },
    ],
    'v1.4.2',
    'windows-x64',
  );
  assert.ok(selected);
  assert.equal(selected.tag, 'v1.4.0');
  assert.equal(selected.assetName, 'open-deeptutor-core-1.4.0-abc123456-x64.tar.gz');
  assert.equal(selectPreviousReleaseRuntimeAsset([], 'v1.4.2', 'windows-x64'), null);

  // 2. Graceful degradation when previous baseline is missing (first release)
  const outDir = path.join(tempRoot, 'out');
  await mkdir(outDir, { recursive: true });
  const baseFile = path.join(tempRoot, 'open-deeptutor-core-1.4.1-aaa-x64.tar.gz');
  const targetFile = path.join(outDir, 'open-deeptutor-core-1.4.2-bbb-x64.tar.gz');
  const baseBuf = makeDeterministicPayload(192 * 1024, 61);
  const targetBuf = Buffer.concat([baseBuf.subarray(0, 160 * 1024), makeDeterministicPayload(8 * 1024, 62), baseBuf.subarray(168 * 1024)]);
  await writeFile(targetFile, targetBuf);

  const missingSkip = await buildDeltaReleaseArtifacts({
    baseArchivePath: path.join(tempRoot, 'nonexistent.tar.gz'),
    baseVersion: '1.4.1',
    targetArchivePath: targetFile,
    targetVersion: '1.4.2',
    targetId: 'windows-x64',
    outDir,
    allowMissingBase: true,
    allowNewKey: true,
  });
  assert.equal(missingSkip.skipped, true);
  assert.equal(missingSkip.reason, 'missing_base');

  // 3. Full signed .delta + .delta.json generation + SHA256SUMS.txt refresh
  await writeFile(baseFile, baseBuf);
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const pubPem = path.join(tempRoot, 'pub.pem');
  await writeFile(pubPem, publicKey.export({ type: 'spki', format: 'pem' }));

  const built = await buildDeltaReleaseArtifacts({
    baseArchivePath: baseFile,
    baseVersion: 'v1.4.1',
    targetArchivePath: targetFile,
    targetVersion: 'v1.4.2',
    targetId: 'windows-x64',
    outDir,
    patchBaseUrl: 'https://releases.lucern.cc/releases/v1.4.2',
    privateKey,
    publicKeyPath: pubPem,
    refreshSha256Sums: true,
  });
  assert.equal(built.skipped, false);
  assert.equal(built.deltaFileName, 'Lucern-Delta-v1.4.1-to-v1.4.2-windows-x64.delta');
  assert.equal(built.manifestFileName, 'Lucern-Delta-v1.4.1-to-v1.4.2-windows-x64.delta.json');
  assert.ok(built.patchRatio < 0.15);

  const parsedManifest = JSON.parse(await readFile(built.manifestPath, 'utf8'));
  assert.equal(verifyDeltaManifestSignature(parsedManifest, publicKey), true);
  assert.equal(parsedManifest.patches[0].url, 'https://releases.lucern.cc/releases/v1.4.2/Lucern-Delta-v1.4.1-to-v1.4.2-windows-x64.delta');
  assert.equal(parsedManifest.fullPackage.url, 'https://releases.lucern.cc/releases/v1.4.2/open-deeptutor-core-1.4.2-bbb-x64.tar.gz');

  const sums = await readFile(path.join(outDir, 'SHA256SUMS.txt'), 'utf8');
  assert.ok(sums.includes(`${await sha256File(built.deltaPath)}  ${built.deltaFileName}`));
  assert.ok(sums.includes(`${await sha256File(built.manifestPath)}  ${built.manifestFileName}`));

  // 4. Patch ratio guard skips unbeneficial deltas cleanly without overwriting outputs
  const unrelatedBase = path.join(tempRoot, 'unrelated.tar.gz');
  await writeFile(unrelatedBase, makeDeterministicPayload(192 * 1024, 99999));
  const ratioSkip = await buildDeltaReleaseArtifacts({
    baseArchivePath: unrelatedBase,
    baseVersion: '1.3.0',
    targetArchivePath: targetFile,
    targetVersion: '1.4.2',
    targetId: 'windows-x64',
    outDir,
    maxPatchRatio: 0.5,
    privateKey,
    publicKeyPath: pubPem,
  });
  assert.equal(ratioSkip.skipped, true);
  assert.equal(ratioSkip.reason, 'patch_too_large');

  // 5. Verify workflow, main.mjs, and preload wiring
  const workflow = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  assert.match(workflow, /build-delta-patch\.mjs\s+--select-previous-from/);
  assert.match(workflow, /gh release download "\$prev_tag" --repo "\$GITHUB_REPOSITORY"/);
  assert.match(workflow, /HAS_R2_RELEASES:-false/);
  assert.match(workflow, /--allow-missing-base/);
  assert.match(workflow, /--refresh-sha256sums/);
  assert.match(workflow, /out\/\*\.delta\s+out\/\*\.delta\.json/);

  const mainSrc = await readFile(path.join(desktopRoot, 'src/main.mjs'), 'utf8');
  assert.match(mainSrc, /desktop:download-update-artifact/);
  assert.match(mainSrc, /desktop:stage-delta-update/);
  assert.match(mainSrc, /TRUSTED_UPDATE_DOWNLOAD_HOSTS/);
  assert.match(mainSrc, /github-releases\.githubusercontent\.com/);

  const preloadSrc = await readFile(path.join(desktopRoot, 'src/learning-browser-preload.cjs'), 'utf8');
  assert.match(preloadSrc, /downloadUpdateArtifact/);
  assert.match(preloadSrc, /stageDeltaUpdate/);
  assert.match(preloadSrc, /onUpdateDownloadProgress/);
});

test('selectPreviousReleaseRuntimeAsset rejects cross-OS assets and prefers exact targetId match', () => {
  const releases = [
    {
      tag_name: 'v1.4.1',
      draft: false,
      prerelease: false,
      assets: [
        { name: 'open-deeptutor-core-1.4.1-macos-x64.tar.gz', size: 200_000_000, state: 'uploaded' },
        { name: 'open-deeptutor-core-1.4.1-linux-x64.tar.gz', size: 200_000_000, state: 'uploaded' },
      ],
    },
    {
      tag_name: 'v1.4.0',
      draft: false,
      prerelease: false,
      assets: [
        { name: 'open-deeptutor-core-1.4.0-x64.tar.gz', size: 195_000_000, state: 'uploaded' },
        { name: 'open-deeptutor-core-1.4.0-windows-x64.tar.gz', size: 196_000_000, state: 'uploaded' },
      ],
    },
  ];
  const winSel = selectPreviousReleaseRuntimeAsset(releases, 'v1.4.2', 'windows-x64');
  assert.ok(winSel);
  assert.equal(winSel.tag, 'v1.4.0', 'Must skip v1.4.1 macos/linux-only assets for windows-x64');
  assert.equal(winSel.assetName, 'open-deeptutor-core-1.4.0-windows-x64.tar.gz');

  const macSel = selectPreviousReleaseRuntimeAsset(releases, 'v1.4.2', 'macos-x64');
  assert.ok(macSel);
  assert.equal(macSel.tag, 'v1.4.1');
  assert.equal(macSel.assetName, 'open-deeptutor-core-1.4.1-macos-x64.tar.gz');
});

test('applyDeltaUpdateWithFallback falls back with base_archive_missing when baseFilePath is absent or ENOENT', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-delta-nobase-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const base = makeDeterministicPayload(128 * 1024, 701);
  const target = Buffer.concat([base.subarray(0, 64 * 1024), makeDeterministicPayload(16 * 1024, 702), base.subarray(80 * 1024)]);
  const patchResult = createDeltaPatch(base, target);
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const unsigned = createDeltaManifest({
    baseVersion: '1.4.1',
    targetVersion: '1.4.2',
    patchResult,
    fullPackageFilename: 'open-deeptutor-core-1.4.2-x64.tar.gz',
  });
  const sig = sign(null, Buffer.from(canonicalDeltaManifest(unsigned)), privateKey).toString('base64');
  const signedManifest = validateDeltaManifest({ ...unsigned.toJSON(), signature: sig });

  for (const [label, missingPath] of [
    ['empty-string', ''],
    ['enoent-path', path.join(tempRoot, 'does-not-exist.tar.gz')],
  ]) {
    const outPath = path.join(tempRoot, `out-${label}.tar.gz`);
    const res = await applyDeltaUpdateWithFallback({
      manifest: signedManifest,
      baseFilePath: missingPath,
      targetFilePath: outPath,
      stageDir: path.join(tempRoot, `stage-${label}`),
      publicKey,
      patchProvider: async () => {
        throw new Error('patchProvider must not run when base archive is missing');
      },
      fullPackageProvider: async () => target,
    });
    assert.equal(res.ok, true, `${label} should recover via full fallback`);
    assert.equal(res.mode, 'full_fallback');
    assert.equal(res.fallbackUsed, true);
    assert.equal(res.fallbackReason, 'base_archive_missing');
    assert.equal(await sha256File(outPath), sha256Buffer(target));
  }
});

test('downloadFileWithRange strips auth/cookie on cross-origin redirect, refreshes expired redirects, guards stale resume metadata, and caps retry progress', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-range-hardening-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const payload = makeDeterministicPayload(384 * 1024, 808);
  const payloadSha = sha256Buffer(payload);
  const seenCdnHeaders = [];
  let cdnTokenVersion = 1;
  let expired403Triggered = false;
  let injectedChunkReset = false;

  // Target "CDN" server on a distinct port (different origin)
  const cdnSrv = await startTestHttpServer((req, res) => {
    seenCdnHeaders.push({ ...req.headers });
    // Simulate expired presigned token on chunk request when path is /v1
    if (req.url === '/v1' && req.method === 'GET' && !expired403Triggered && req.headers.range && !req.headers.range.startsWith('bytes=0-')) {
      expired403Triggered = true;
      cdnTokenVersion = 2;
      res.writeHead(403, { 'Content-Type': 'text/plain' });
      res.end('Signature expired');
      return;
    }
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': 'bytes',
        'Content-Length': String(payload.length),
        ETag: '"cdn-etag-1"',
      });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, payload.length);
    if (!parsed) {
      res.writeHead(200, { 'Content-Length': String(payload.length) });
      res.end(payload);
      return;
    }
    const slice = payload.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
      'Content-Length': String(slice.length),
      ETag: '"cdn-etag-1"',
    });
    // Inject a mid-chunk disconnect once to verify per-chunk progress tracking never double-counts
    if (!injectedChunkReset && parsed.start > 0 && slice.length > 16 * 1024) {
      injectedChunkReset = true;
      res.write(slice.subarray(0, 12 * 1024));
      setTimeout(() => res.destroy(), 10);
      return;
    }
    res.end(slice);
  });
  t.after(() => cdnSrv.close());

  // Origin server redirecting cross-origin to cdnSrv
  const originSrv = await startTestHttpServer((req, res) => {
    res.writeHead(302, { Location: `${cdnSrv.baseUrl}/v${cdnTokenVersion}` });
    res.end();
  });
  t.after(() => originSrv.close());

  const progressEvents = [];
  const dest = path.join(tempRoot, 'redirected.bin');
  const res = await downloadFileWithRange({
    url: `${originSrv.baseUrl}/release/asset.tar.gz`,
    destPath: dest,
    expectedSha256: payloadSha,
    concurrency: 4,
    minChunkBytes: 48 * 1024,
    minRangeFileSize: 64 * 1024,
    maxChunkRetries: 3,
    retryDelayMs: 5,
    headers: {
      Authorization: 'Bearer super-secret-token',
      Cookie: 'session=secret',
      'X-Lucern-Client': 'desktop-test',
    },
    onProgress: p => progressEvents.push(p),
  });
  assert.equal(res.mode, 'range');
  assert.equal(res.sha256, payloadSha);
  assert.equal(expired403Triggered, true, 'Must exercise expired-redirect 403 refresh');
  assert.equal(injectedChunkReset, true, 'Must exercise mid-chunk retry');
  assert.ok(seenCdnHeaders.length >= 4);
  for (const h of seenCdnHeaders) {
    assert.equal(h.authorization, undefined, 'Cross-origin redirect must strip Authorization');
    assert.equal(h.cookie, undefined, 'Cross-origin redirect must strip Cookie');
    assert.equal(h['x-lucern-client'], 'desktop-test');
  }
  for (const p of progressEvents) {
    assert.ok(p.downloadedBytes <= payload.length, `Progress must never exceed totalBytes (${p.downloadedBytes} > ${payload.length})`);
  }

  // Verify stale resume metadata is invalidated when ETag vanishes and Last-Modified changes
  const freshPayload = makeDeterministicPayload(192 * 1024, 909);
  const freshSha = sha256Buffer(freshPayload);
  const staleSrv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': 'bytes',
        'Content-Length': String(freshPayload.length),
        'Last-Modified': 'Wed, 21 Oct 2026 07:28:00 GMT',
      });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, freshPayload.length);
    const slice = freshPayload.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${freshPayload.length}`,
      'Content-Length': String(slice.length),
      'Last-Modified': 'Wed, 21 Oct 2026 07:28:00 GMT',
    });
    res.end(slice);
  });
  t.after(() => staleSrv.close());

  const staleDest = path.join(tempRoot, 'stale-resume.bin');
  const staleStateDir = `${staleDest}.dlparts`;
  await mkdir(staleStateDir, { recursive: true });
  const fakeChunks = planRangeChunks(freshPayload.length, { concurrency: 4, minChunkBytes: 32 * 1024 });
  await writeFile(
    path.join(staleStateDir, 'meta.json'),
    JSON.stringify({
      version: 1,
      url: `${staleSrv.baseUrl}/asset.bin`,
      totalBytes: freshPayload.length,
      etag: '"old-etag-that-vanished"',
      lastModified: 'Tue, 20 Oct 2026 00:00:00 GMT',
      expectedSha256: '',
      chunks: fakeChunks,
    }),
  );
  // Seed garbage in part-0000.bin — if stale meta were erroneously reused, output would be corrupted!
  await writeFile(path.join(staleStateDir, 'part-0000.bin'), Buffer.alloc(fakeChunks[0].size, 0xaa));

  const freshRes = await downloadFileWithRange({
    url: `${staleSrv.baseUrl}/asset.bin`,
    destPath: staleDest,
    concurrency: 4,
    minChunkBytes: 32 * 1024,
    minRangeFileSize: 64 * 1024,
  });
  assert.equal(freshRes.resumedBytes, 0, 'Stale .dlparts must be discarded when ETag vanishes and Last-Modified changed');
  assert.equal(freshRes.sha256, freshSha);
});

test('createDeterministicTarGz isolates subgroup gzip members so early file growth does not cascade-invalidate sibling trees', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-tar-subgroup-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const writeTree = async (dir, apiGrowthBytes) => {
    await mkdir(path.join(dir, 'core', 'deeptutor', 'api'), { recursive: true });
    await mkdir(path.join(dir, 'core', 'deeptutor', 'services'), { recursive: true });
    await mkdir(path.join(dir, 'web', '.next', 'static', 'chunks'), { recursive: true });

    // Early file in api/ grows across versions (used to shift fixed-offset gzip members!)
    await writeFile(
      path.join(dir, 'core', 'deeptutor', 'api', 'a_main.py'),
      'x = 1\n' + makeDeterministicPayload(32 * 1024 + apiGrowthBytes, 1001).toString('base64'),
    );
    // Unchanged sibling trees totaling ~1 MiB
    for (let i = 0; i < 6; i += 1) {
      await writeFile(
        path.join(dir, 'core', 'deeptutor', 'services', `svc_${i}.py`),
        makeDeterministicPayload(96 * 1024, 2000 + i).toString('base64'),
      );
      await writeFile(
        path.join(dir, 'web', '.next', 'static', 'chunks', `chunk_${i}.js`),
        makeDeterministicPayload(96 * 1024, 3000 + i).toString('base64'),
      );
    }
  };

  const prevDir = path.join(tempRoot, 'v1');
  const currDir = path.join(tempRoot, 'v2');
  await writeTree(prevDir, 0);
  await writeTree(currDir, 12 * 1024);

  const prevTar = path.join(tempRoot, 'v1.tar.gz');
  const currTar = path.join(tempRoot, 'v2.tar.gz');
  await createDeterministicTarGz({ sourceDir: prevDir, outFile: prevTar, memberBytes: 512 * 1024 });
  await createDeterministicTarGz({ sourceDir: currDir, outFile: currTar, memberBytes: 512 * 1024 });

  const prevBuf = await readFile(prevTar);
  const currBuf = await readFile(currTar);
  const patch = createDeltaPatch(prevBuf, currBuf);
  const ratio = patch.compressedSize / currBuf.length;
  assert.ok(
    ratio < 0.12,
    `Subgroup gzip alignment should keep early-growth delta < 12%, got ${(ratio * 100).toFixed(2)}% (${patch.compressedSize}B / ${currBuf.length}B)`,
  );
});

test('applyDeltaUpdateWithFallback cleans completed resumeDir downloads after delta success, full fallback, and mismatch rejection while preserving .dlparts on disconnect and leaving caller-owned paths untouched', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-resume-cleanup-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  // Build realistic payloads large enough (> 128 KiB) to exercise multi-chunk HTTP Range downloads.
  const base = makeDeterministicPayload(384 * 1024, 9101);
  const target = Buffer.concat([
    base.subarray(0, 128 * 1024),
    makeDeterministicPayload(160 * 1024, 9102),
    base.subarray(288 * 1024),
  ]);
  const patchResult = createDeltaPatch(base, target);
  assert.ok(patchResult.compressedSize > 64 * 1024, `Expected patch > 64 KiB for range test, got ${patchResult.compressedSize}`);

  let failPatchMidTransfer = false;
  let failFullMidTransfer = false;
  let fullDisconnectCount = 0;

  const srv = await startTestHttpServer((req, res) => {
    const asset = req.url === '/patch.delta' ? patchResult.compressed : req.url === '/full.tar.gz' ? target : null;
    if (!asset) {
      res.writeHead(404);
      res.end();
      return;
    }
    if (req.method === 'HEAD') {
      res.writeHead(200, {
        'Accept-Ranges': 'bytes',
        'Content-Length': String(asset.length),
        ETag: `"etag-${req.url}"`,
      });
      res.end();
      return;
    }
    const parsed = parseRangeHeader(req.headers.range, asset.length);
    if (!parsed) {
      res.writeHead(200, { 'Content-Length': String(asset.length), ETag: `"etag-${req.url}"` });
      res.end(asset);
      return;
    }
    const slice = asset.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${asset.length}`,
      'Content-Length': String(slice.length),
      ETag: `"etag-${req.url}"`,
    });
    if (failPatchMidTransfer && req.url === '/patch.delta' && parsed.start > 0) {
      res.write(slice.subarray(0, Math.min(4 * 1024, slice.length)));
      setTimeout(() => res.destroy(), 10);
      return;
    }
    if (failFullMidTransfer && req.url === '/full.tar.gz' && parsed.start > 0) {
      fullDisconnectCount += 1;
      res.write(slice.subarray(0, Math.min(8 * 1024, slice.length)));
      setTimeout(() => res.destroy(), 10);
      return;
    }
    res.end(slice);
  });
  t.after(() => srv.close());

  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const unsigned = createDeltaManifest({
    baseVersion: '1.4.1',
    targetVersion: '1.4.2',
    patchResult,
    patchBaseUrl: srv.baseUrl,
    fullPackageFilename: 'full.tar.gz',
    fullPackageUrl: `${srv.baseUrl}/full.tar.gz`,
  });
  const unsignedJson = {
    ...unsigned.toJSON(),
    patches: unsigned.toJSON().patches.map(p => ({ ...p, url: `${srv.baseUrl}/patch.delta` })),
  };
  const sig = sign(null, Buffer.from(canonicalDeltaManifest(unsignedJson)), privateKey).toString('base64');
  const signedManifest = validateDeltaManifest({ ...unsignedJson, signature: sig });

  const baseFile = path.join(tempRoot, 'base.tar.gz');
  await writeFile(baseFile, base);

  const dirExists = async dirPath => {
    try {
      await stat(dirPath);
      return true;
    } catch {
      return false;
    }
  };

  // 1. Delta success leaves zero completed files in resumeDir (and removes empty resumeDir)
  const deltaResumeDir = path.join(tempRoot, 'resume-delta');
  const deltaTarget = path.join(tempRoot, 'out-delta.tar.gz');
  const deltaRes = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: baseFile,
    targetFilePath: deltaTarget,
    stageDir: path.join(tempRoot, 'stage-delta'),
    publicKey,
    downloadOptions: {
      resumeDir: deltaResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
    },
  });
  assert.equal(deltaRes.ok, true);
  assert.equal(deltaRes.mode, 'delta');
  assert.equal(await sha256File(deltaTarget), sha256Buffer(target));
  assert.equal(await dirExists(deltaResumeDir), false, 'Empty resumeDir must be cleaned after delta success');

  // 2. Full-package fallback leaves zero completed files in resumeDir (and removes empty resumeDir)
  const fullResumeDir = path.join(tempRoot, 'resume-full');
  const fullTarget = path.join(tempRoot, 'out-full.tar.gz');
  const fullRes = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: '', // forces base_archive_missing -> full fallback
    targetFilePath: fullTarget,
    stageDir: path.join(tempRoot, 'stage-full'),
    publicKey,
    downloadOptions: {
      resumeDir: fullResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
    },
  });
  assert.equal(fullRes.ok, true);
  assert.equal(fullRes.mode, 'full_fallback');
  assert.equal(await sha256File(fullTarget), sha256Buffer(target));
  assert.equal(await dirExists(fullResumeDir), false, 'Empty resumeDir must be cleaned after full fallback success');

  // 3. Mid-transfer disconnect preserves .dlparts in resumeDir; subsequent retry resumes and cleans up completely
  const retryResumeDir = path.join(tempRoot, 'resume-disconnect');
  const retryTarget = path.join(tempRoot, 'out-retry.tar.gz');
  failFullMidTransfer = true;
  const failedAttempt = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: '',
    targetFilePath: retryTarget,
    stageDir: path.join(tempRoot, 'stage-retry-1'),
    publicKey,
    downloadOptions: {
      resumeDir: retryResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
      maxChunkRetries: 0,
      fallbackToSingleStream: false,
      retryDelayMs: 5,
    },
  });
  assert.equal(failedAttempt.ok, false);
  assert.ok(fullDisconnectCount > 0, 'Must exercise mid-transfer disconnect');
  assert.equal(await dirExists(retryResumeDir), true, 'resumeDir must remain when .dlparts is present');
  const leftoverOnDisconnect = await readdir(retryResumeDir);
  assert.deepEqual(
    leftoverOnDisconnect,
    ['full.tar.gz.dlparts'],
    `Expected only .dlparts preserved on disconnect, got ${JSON.stringify(leftoverOnDisconnect)}`,
  );

  // Recover network and retry — must resume from preserved .dlparts and then remove everything cleanly
  failFullMidTransfer = false;
  let maxObservedResumedBytes = 0;
  const resumedAttempt = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: '',
    targetFilePath: retryTarget,
    stageDir: path.join(tempRoot, 'stage-retry-2'),
    publicKey,
    downloadOptions: {
      resumeDir: retryResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
      onProgress: p => {
        if (p.resumedBytes > maxObservedResumedBytes) maxObservedResumedBytes = p.resumedBytes;
      },
    },
  });
  assert.equal(resumedAttempt.ok, true);
  assert.equal(resumedAttempt.mode, 'full_fallback');
  assert.ok(maxObservedResumedBytes > 0, `Expected resume from preserved .dlparts, got resumedBytes=${maxObservedResumedBytes}`);
  assert.equal(await sha256File(retryTarget), sha256Buffer(target));
  assert.equal(await dirExists(retryResumeDir), false, 'resumeDir must be cleaned once resumed transfer succeeds');

  // 4. Verification mismatch (maxOutputBytes) also cleans completed file from resumeDir
  const mismatchResumeDir = path.join(tempRoot, 'resume-mismatch');
  const mismatchTarget = path.join(tempRoot, 'out-mismatch.tar.gz');
  const mismatchRes = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: '',
    targetFilePath: mismatchTarget,
    stageDir: path.join(tempRoot, 'stage-mismatch'),
    publicKey,
    maxOutputBytes: target.length - 1,
    downloadOptions: {
      resumeDir: mismatchResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
    },
  });
  assert.equal(mismatchRes.ok, false);
  assert.equal(await dirExists(mismatchResumeDir), false, 'Rejected full download must not leak in resumeDir');

  // 5. Patch mid-transfer disconnect -> full fallback succeeds -> superseded patch .dlparts & completed full archive are both cleaned
  const patchFailResumeDir = path.join(tempRoot, 'resume-patch-disconnect-fallback');
  const patchFailTarget = path.join(tempRoot, 'out-patch-disconnect-fallback.tar.gz');
  failPatchMidTransfer = true;
  const patchFailFallbackRes = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: baseFile,
    targetFilePath: patchFailTarget,
    stageDir: path.join(tempRoot, 'stage-patch-disconnect-fallback'),
    publicKey,
    downloadOptions: {
      resumeDir: patchFailResumeDir,
      concurrency: 4,
      minChunkBytes: 32 * 1024,
      minRangeFileSize: 64 * 1024,
      maxChunkRetries: 0,
      fallbackToSingleStream: false,
      retryDelayMs: 5,
    },
  });
  failPatchMidTransfer = false;
  assert.equal(patchFailFallbackRes.ok, true);
  assert.equal(patchFailFallbackRes.mode, 'full_fallback');
  assert.equal(await sha256File(patchFailTarget), sha256Buffer(target));
  assert.equal(
    await dirExists(patchFailResumeDir),
    false,
    'Completed full fallback must clean both completed full archive and superseded patch .dlparts',
  );

  // 6. Caller-owned paths returned by custom providers are NEVER deleted, and untouched pre-existing resumeDir stays intact
  const callerOwnedDir = path.join(tempRoot, 'caller-owned');
  const untouchedResumeDir = path.join(tempRoot, 'unused-resume');
  await mkdir(callerOwnedDir, { recursive: true });
  await mkdir(untouchedResumeDir, { recursive: true });
  const callerPatchPath = path.join(callerOwnedDir, 'my-patch.delta');
  await writeFile(callerPatchPath, patchResult.compressed);
  const customTarget = path.join(tempRoot, 'out-custom.tar.gz');
  const customRes = await applyDeltaUpdateWithFallback({
    manifest: signedManifest,
    baseFilePath: baseFile,
    targetFilePath: customTarget,
    stageDir: path.join(tempRoot, 'stage-custom'),
    publicKey,
    patchProvider: async () => callerPatchPath,
    downloadOptions: {
      resumeDir: untouchedResumeDir,
    },
  });
  assert.equal(customRes.ok, true);
  assert.equal(customRes.mode, 'delta');
  assert.equal(await dirExists(callerPatchPath), true, 'Caller-owned patch file must never be deleted');
  assert.equal(await dirExists(untouchedResumeDir), true, 'Untouched caller resumeDir must not be deleted when custom provider handled the update');
});

test('probeRangeSupport and downloadFileWithRange handle verb-bound presigned redirects without sending GET to HEAD-only endpoints', async t => {
  const tempRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-verb-bound-redirect-'));
  t.after(() => rm(tempRoot, { recursive: true, force: true }));

  const payload = makeDeterministicPayload(320 * 1024, 9202);
  const payloadSha = sha256Buffer(payload);

  // Mutable behavior flags per scenario
  let headMode = 'range'; // 'range' | 'none' | 'omit_accept_ranges' | 'forbid_403'
  let getSupportsRange = true;
  let headOnlyGetCount = 0;
  let getSignedHeadCount = 0;
  let cdnSawAuthHeader = false;
  let originGetSawAuthHeader = false;

  // HEAD-only presigned CDN endpoint: strictly rejects GET with 403
  const headOnlySrv = await startTestHttpServer((req, res) => {
    if (req.headers.authorization) cdnSawAuthHeader = true;
    if (req.method !== 'HEAD') {
      headOnlyGetCount += 1;
      res.writeHead(403, { 'Content-Type': 'text/plain' });
      res.end('HEAD-signed URL does not permit GET');
      return;
    }
    if (headMode === 'forbid_403') {
      res.writeHead(403, { 'Content-Type': 'application/xml', 'Content-Length': '147' });
      res.end();
      return;
    }
    if (headMode === 'none') {
      res.writeHead(200, {
        'Accept-Ranges': 'none',
        'Content-Length': String(payload.length),
        ETag: '"verb-bound-etag"',
      });
      res.end();
      return;
    }
    if (headMode === 'omit_accept_ranges') {
      res.writeHead(200, {
        'Content-Length': String(payload.length),
        ETag: '"verb-bound-etag"',
      });
      res.end();
      return;
    }
    res.writeHead(200, {
      'Accept-Ranges': 'bytes',
      'Content-Length': String(payload.length),
      ETag: '"verb-bound-etag"',
    });
    res.end();
  });
  t.after(() => headOnlySrv.close());

  // GET-signed CDN endpoint: strictly rejects HEAD with 403
  const getSignedSrv = await startTestHttpServer((req, res) => {
    if (req.headers.authorization) cdnSawAuthHeader = true;
    if (req.method !== 'GET') {
      getSignedHeadCount += 1;
      res.writeHead(403, { 'Content-Type': 'text/plain' });
      res.end('GET-signed URL does not permit HEAD');
      return;
    }
    const parsed = getSupportsRange ? parseRangeHeader(req.headers.range, payload.length) : null;
    if (!parsed) {
      res.writeHead(200, {
        'Content-Length': String(payload.length),
        ETag: '"verb-bound-etag"',
      });
      res.end(payload);
      return;
    }
    const slice = payload.subarray(parsed.start, parsed.end + 1);
    res.writeHead(206, {
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${parsed.start}-${parsed.end}/${payload.length}`,
      'Content-Length': String(slice.length),
      ETag: '"verb-bound-etag"',
    });
    res.end(slice);
  });
  t.after(() => getSignedSrv.close());

  // Origin server issuing method-bound 302 redirects (like S3/R2/Azure/GitHub Releases presigners)
  const originSrv = await startTestHttpServer((req, res) => {
    if (req.method === 'HEAD') {
      res.writeHead(302, { Location: `${headOnlySrv.baseUrl}/presigned-head` });
      res.end();
      return;
    }
    if (req.headers.authorization === 'Bearer origin-token') originGetSawAuthHeader = true;
    res.writeHead(302, { Location: `${getSignedSrv.baseUrl}/presigned-get` });
    res.end();
  });
  t.after(() => originSrv.close());

  const originUrl = `${originSrv.baseUrl}/releases/v1.4.2/open-deeptutor-core.tar.gz`;

  const authHeaders = { Authorization: 'Bearer origin-token' };

  // Scenario A: HEAD -> 200 Accept-Ranges: bytes (HEAD-only endpoint), GET -> GET-signed endpoint
  // Use maxChunkRetries: 0 so any erroneous GET to headOnlySrv would immediately fail!
  headMode = 'range';
  getSupportsRange = true;
  const probeA = await probeRangeSupport(originUrl, { headers: authHeaders });
  assert.equal(probeA.probeMethod, 'HEAD');
  assert.equal(probeA.supportsRange, true);
  const resA = await downloadFileWithRange({
    url: originUrl,
    destPath: path.join(tempRoot, 'verb-range.bin'),
    expectedSha256: payloadSha,
    headers: authHeaders,
    concurrency: 4,
    minChunkBytes: 48 * 1024,
    minRangeFileSize: 64 * 1024,
    maxChunkRetries: 0,
    fallbackToSingleStream: false,
  });
  assert.equal(resA.mode, 'range');
  assert.equal(resA.sha256, payloadSha);
  assert.equal(headOnlyGetCount, 0, 'Must never send GET to HEAD-only presigned redirect in Range mode');

  // Scenario B: HEAD -> 200 Accept-Ranges: none -> single-stream fallback must use original url (not HEAD-only redirect)
  headMode = 'none';
  const resB = await downloadFileWithRange({
    url: originUrl,
    destPath: path.join(tempRoot, 'verb-single-none.bin'),
    expectedSha256: payloadSha,
    concurrency: 4,
    minChunkBytes: 48 * 1024,
    minRangeFileSize: 64 * 1024,
    maxSingleRetries: 0,
  });
  assert.equal(resB.mode, 'single');
  assert.equal(resB.fallbackReason, 'accept_ranges_none');
  assert.equal(resB.sha256, payloadSha);
  assert.equal(headOnlyGetCount, 0, 'Must never send GET to HEAD-only presigned redirect on Accept-Ranges: none fallback');

  // Scenario B2: HEAD -> 200 Accept-Ranges: bytes, single-chunk plan fallback must also use original url
  headMode = 'range';
  const resB2 = await downloadFileWithRange({
    url: originUrl,
    destPath: path.join(tempRoot, 'verb-single-plan.bin'),
    expectedSha256: payloadSha,
    concurrency: 4,
    minChunkBytes: payload.length, // forces planRangeChunks -> 1 chunk
    minRangeFileSize: 0,
    maxSingleRetries: 0,
  });
  assert.equal(resB2.mode, 'single');
  assert.equal(resB2.fallbackReason, 'single_chunk_plan');
  assert.equal(resB2.sha256, payloadSha);
  assert.equal(headOnlyGetCount, 0, 'Must never send GET to HEAD-only presigned redirect on single_chunk_plan fallback');

  // Scenario C: HEAD -> 200 omitting Accept-Ranges -> GET Range: bytes=0-0 fallback probe hits original url
  headMode = 'omit_accept_ranges';
  getSupportsRange = true;
  originGetSawAuthHeader = false;
  const probeC = await probeRangeSupport(originUrl, { headers: authHeaders });
  assert.equal(probeC.probeMethod, 'GET');
  assert.equal(probeC.supportsRange, true);
  assert.equal(probeC.resolvedUrl, `${getSignedSrv.baseUrl}/presigned-get`);
  assert.equal(originGetSawAuthHeader, true, 'GET fallback probe must send original headers to origin url');
  assert.equal(cdnSawAuthHeader, false, 'Cross-origin presigned redirects must never receive Authorization');
  const resC = await downloadFileWithRange({
    url: originUrl,
    destPath: path.join(tempRoot, 'verb-omit-ar.bin'),
    expectedSha256: payloadSha,
    concurrency: 4,
    minChunkBytes: 48 * 1024,
    minRangeFileSize: 64 * 1024,
    maxChunkRetries: 0,
    fallbackToSingleStream: false,
  });
  assert.equal(resC.mode, 'range');
  assert.equal(resC.sha256, payloadSha);
  assert.equal(headOnlyGetCount, 0, 'GET Range probe must hit original url rather than headResolvedUrl');

  // Scenario D: HEAD -> 403 (with 147-byte XML error Content-Length) -> GET probe recovers for both Range and 200 single-stream
  headMode = 'forbid_403';
  getSupportsRange = true;
  const probeD1 = await probeRangeSupport(originUrl);
  assert.equal(probeD1.probeMethod, 'GET');
  assert.equal(probeD1.supportsRange, true);
  assert.equal(probeD1.totalBytes, payload.length);

  getSupportsRange = false;
  const probeD2 = await probeRangeSupport(originUrl);
  assert.equal(probeD2.probeMethod, 'GET');
  assert.equal(probeD2.supportsRange, false);
  assert.equal(probeD2.totalBytes, payload.length);
  const resD2 = await downloadFileWithRange({
    url: originUrl,
    destPath: path.join(tempRoot, 'verb-head403-single.bin'),
    expectedSha256: payloadSha,
    concurrency: 4,
    minChunkBytes: 48 * 1024,
    minRangeFileSize: 64 * 1024,
    maxSingleRetries: 0,
  });
  assert.equal(resD2.mode, 'single');
  assert.equal(resD2.sha256, payloadSha);
  assert.equal(headOnlyGetCount, 0, 'HEAD-only endpoint must receive zero GET requests across all scenarios');
  assert.equal(getSignedHeadCount, 0, 'GET-signed endpoint must receive zero HEAD requests across all scenarios');
});

test('desktop stages the reconstructed archive only after checking both release signatures', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'Lucern 增量验收 '));
  t.after(() => rm(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }));
  const downloads = path.join(root, 'downloads');
  const sourceDir = path.join(root, 'source');
  const userRoot = path.join(root, 'user');
  await mkdir(downloads);
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  for (const [n, rel] of criticalPaths(process.platform).entries()) {
    const file = path.join(sourceDir, rel);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, makeDeterministicPayload(128 * 1024, 50 + n));
  }
  const baseArchivePath = path.join(downloads, 'lucern-core-1.4.1.tar.gz');
  const archive = 'lucern-core-1.4.2.tar.gz';
  const full = path.join(root, archive);
  const targetArchivePath = path.join(downloads, archive);
  await createDeterministicTarGz({ sourceDir, outFile: baseArchivePath });
  const original = await sha256File(baseArchivePath);
  await writeFile(path.join(sourceDir, 'web/server.js'), 'updated server');
  await createDeterministicTarGz({ sourceDir, outFile: full });
  const built = await buildDeltaReleaseArtifacts({
    baseArchivePath, targetArchivePath: full, baseVersion: '1.4.1', targetVersion: '1.4.2',
    privateKey, publicKeyPath: null, outDir: downloads,
  });
  assert.equal(built.skipped, false);
  const deltaManifest = JSON.parse(await readFile(built.manifestPath, 'utf8'));
  assert.equal(deltaManifest.patches.length, 1);
  const runtime = {
    formatVersion: 1, protocolVersion: 1, platform: process.platform, arch: process.arch,
    runtimeId: '1.4.2-abcdef012-' + process.arch, coreVersion: '1.4.2',
    archive, sha256: await sha256File(full),
  };
  const signed = sign(null, Buffer.from(canonicalManifest(runtime)), privateKey).toString('base64');
  const opts = {
    userRoot, targetArchivePath, baseArchivePath, publicKey, deltaManifest,
    stageDir: path.join(userRoot, 'delta-staging'),
    patchProvider: () => built.manifestPath.slice(0, -5),
  };
  const invalid = await stageDeltaRuntimeUpdate({
    ...opts, deltaManifest: { ...deltaManifest, signature: signed },
  });
  assert.equal(invalid.ok, false);
  await assert.rejects(stat(targetArchivePath), { code: 'ENOENT' });
  const delta = await stageDeltaRuntimeUpdate(opts);
  assert.equal(delta.ok, true);
  assert.equal(delta.mode, 'delta');
  assert.equal(delta.targetSha256, runtime.sha256);
  assert.deepEqual(await readFile(targetArchivePath), await readFile(full));
  const manifestFile = path.join(downloads, 'runtime.manifest.json');
  const install = async signature => {
    await writeFile(manifestFile, JSON.stringify({ ...runtime, signature }));
    return stageRuntimeUpdate({
      manifestFile, userRoot, publicKey, currentManifest: { coreVersion: '1.4.1' },
      operationId: 'signed-delta', runtimeId: runtime.runtimeId, expectedVersion: '1.4.2',
      manifestSha256: await sha256File(manifestFile),
    });
  };
  await assert.rejects(install(deltaManifest.signature), /signature/i);
  await assert.rejects(stat(path.join(userRoot, STAGING_RUNTIME_FILE)), { code: 'ENOENT' });
  const staged = await install(signed);
  assert.equal(await readFile(path.join(staged.destination, 'web/server.js'), 'utf8'), 'updated server');
  assert.equal(JSON.parse(await readFile(staged.stagingPath, 'utf8')).operationId, 'signed-delta');
  assert.equal(await sha256File(baseArchivePath), original);
});
