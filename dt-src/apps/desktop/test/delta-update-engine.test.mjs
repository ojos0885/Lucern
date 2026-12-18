import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import {
  DeltaReleaseManifest,
  applyDeltaPatch,
  applyDeltaUpdateWithFallback,
  canonicalDeltaManifest,
  createDeltaManifest,
  createDeltaPatch,
  deserializeDeltaPatch,
  serializeDeltaPatch,
  sha256Buffer,
  sha256File,
  validateDeltaManifest,
} from '../src/delta-update-engine.mjs';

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
