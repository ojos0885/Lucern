/**
 * Lucern Desktop CI `.delta` Binary Differential Patch Builder.
 *
 * Generates an LDLT01 binary delta patch (`Lucern-Delta-v<base>-to-v<target>-<targetId>.delta`)
 * and an Ed25519-signed `DeltaReleaseManifest` (`*.delta.json`) between the previous official
 * release's `open-deeptutor-core-*.tar.gz` and the current build's archive.
 *
 * Guarantees:
 * - Round-trip verifies `applyDeltaPatch(base, patch) === target` BEFORE publishing.
 * - Verifies Ed25519 signature against `assets/runtime-public.pem`.
 * - Gracefully skips (exit 0) when `--allow-missing-base` is set and no previous baseline exists,
 *   or when the generated patch exceeds `--max-patch-ratio` (default 0.98).
 */

import { createPrivateKey, createPublicKey, generateKeyPairSync, sign } from 'node:crypto';
import { access, mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  applyDeltaPatch,
  canonicalDeltaManifest,
  createDeltaManifest,
  createDeltaPatch,
  validateDeltaManifest,
  verifyDeltaManifestSignature,
} from '../src/delta-update-engine.mjs';
import { versionAbove, versionParts } from '../src/bundles.mjs';
import { appRoot } from './lib/target.mjs';
import { assertSigningKey } from './lib/signing.mjs';
import { generateSha256Sums } from './sign-windows.mjs';

const DEFAULT_MAX_PATCH_RATIO = 0.98;

async function fileExists(filePath) {
  try {
    await access(filePath);
    return true;
  } catch {
    return false;
  }
}

function compareSemverDesc(tagA, tagB) {
  const a = versionParts(tagA);
  const b = versionParts(tagB);
  if (a && b) {
    for (let i = 0; i < 3; i += 1) {
      if (a[i] !== b[i]) return b[i] - a[i];
    }
    return 0;
  }
  if (a && !b) return -1;
  if (!a && b) return 1;
  return String(tagB).localeCompare(String(tagA));
}

/**
 * Pick the highest prior official (non-draft, non-prerelease) GitHub Release strictly
 * older than `currentTag` that contains an uploaded `open-deeptutor-core-*-<arch>.tar.gz`.
 */
export function selectPreviousReleaseRuntimeAsset(releases, currentTag = '', targetId = 'windows-x64') {
  if (!Array.isArray(releases) || releases.length === 0) return null;
  const cleanCurr = String(currentTag || '').trim();
  const cleanTarget = String(targetId || 'windows-x64').trim().toLowerCase();
  const targetParts = cleanTarget.split('-').filter(Boolean);
  const targetOs = targetParts.length >= 2 ? targetParts[0] : '';
  const arch = (targetParts[targetParts.length - 1] || 'x64').replace(/[^a-z0-9]/gi, '');
  const escapedTarget = cleanTarget.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const exactTargetRe = new RegExp(`^open-deeptutor-core-.*-${escapedTarget}\\.tar\\.gz$`, 'i');
  const legacyArchRe = new RegExp(`^open-deeptutor-core-.*-${arch}\\.tar\\.gz$`, 'i');
  const otherOsTokens = ['windows', 'macos', 'darwin', 'linux'].filter(
    tok => tok !== targetOs && !(targetOs === 'macos' && tok === 'darwin'),
  );
  const hasOtherOsToken = name => {
    const lower = name.toLowerCase();
    return otherOsTokens.some(tok => lower.includes(`-${tok}-`) || lower.includes(`_${tok}_`) || lower.includes(`-${tok}.`));
  };
  const isValidAsset = asset =>
    asset &&
    typeof asset.name === 'string' &&
    (asset.state === undefined || asset.state === 'uploaded') &&
    Number(asset.size || 0) > 0 &&
    !hasOtherOsToken(asset.name);

  const candidates = [];
  for (const rel of releases) {
    if (!rel || typeof rel !== 'object' || rel.draft || rel.prerelease) continue;
    const tag = String(rel.tag_name || '').trim();
    if (!tag || !tag.startsWith('v')) continue;
    if (cleanCurr) {
      if (tag === cleanCurr) continue;
      if (versionParts(cleanCurr) && versionParts(tag) && !versionAbove(cleanCurr, tag)) {
        continue;
      }
    }
    const assets = Array.isArray(rel.assets) ? rel.assets : [];
    const runtimeAsset =
      assets.find(asset => isValidAsset(asset) && exactTargetRe.test(asset.name)) ||
      assets.find(asset => isValidAsset(asset) && legacyArchRe.test(asset.name));
    if (runtimeAsset) {
      candidates.push({
        tag,
        version: tag.replace(/^v/i, ''),
        assetName: runtimeAsset.name,
        assetSize: Number(runtimeAsset.size),
        downloadUrl: String(runtimeAsset.browser_download_url || ''),
      });
    }
  }

  if (candidates.length === 0) return null;
  candidates.sort((a, b) => compareSemverDesc(a.tag, b.tag));
  return candidates[0];
}

/**
 * Rebuild `SHA256SUMS.txt` in `outDir` covering all publishable desktop release assets
 * (Setup.exe, Portable.zip, runtime .tar.gz, .manifest.json, .delta, and .delta.json).
 */
export async function refreshSha256SumsInOutDir(outDir) {
  const resolvedOut = path.resolve(outDir);
  const entries = await readdir(resolvedOut, { withFileTypes: true });
  const files = entries
    .filter(e => {
      if (!e.isFile()) return false;
      const lower = e.name.toLowerCase();
      return (
        lower.endsWith('-setup.exe') ||
        lower.endsWith('-portable.zip') ||
        lower.endsWith('.tar.gz') ||
        lower.endsWith('.manifest.json') ||
        lower.endsWith('.delta') ||
        lower.endsWith('.delta.json')
      );
    })
    .map(e => e.name)
    .sort()
    .map(name => path.join(resolvedOut, name));
  return generateSha256Sums(files, path.join(resolvedOut, 'SHA256SUMS.txt'));
}

async function resolveSigningIdentity({
  privateKey = null,
  signingKeyPem = '',
  keyFile = path.join(appRoot, '.local/signing-private.pem'),
  publicKeyPath = path.join(appRoot, 'assets/runtime-public.pem'),
  allowNewKey = false,
}) {
  let resolvedPrivate = privateKey;
  let generatedDisposable = false;

  if (!resolvedPrivate) {
    if (signingKeyPem && signingKeyPem.trim()) {
      resolvedPrivate = createPrivateKey(signingKeyPem);
    } else if (await fileExists(keyFile)) {
      resolvedPrivate = createPrivateKey(await readFile(keyFile));
    } else if (allowNewKey) {
      const pair = generateKeyPairSync('ed25519');
      resolvedPrivate = pair.privateKey;
      generatedDisposable = true;
    } else {
      throw new Error(
        `Missing signing key (${keyFile} or OPEN_DEEPTUTOR_SIGNING_KEY); pass --new-key only for non-release local tests.`,
      );
    }
  }

  const derivedPublic = createPublicKey(resolvedPrivate);
  if (!generatedDisposable && publicKeyPath && (await fileExists(publicKeyPath))) {
    assertSigningKey(resolvedPrivate, await readFile(publicKeyPath));
  }
  return { privateKey: resolvedPrivate, publicKey: derivedPublic };
}

async function atomicWriteFile(destPath, content) {
  await mkdir(path.dirname(destPath), { recursive: true });
  const tmpPath = `${destPath}.tmp-${process.pid}-${Date.now()}`;
  try {
    await writeFile(tmpPath, content);
    await rename(tmpPath, destPath);
  } catch (error) {
    await rm(tmpPath, { force: true }).catch(() => {});
    throw error;
  }
}

/**
 * Generate, round-trip verify, Ed25519-sign, and publish `.delta` + `.delta.json`.
 */
export async function buildDeltaReleaseArtifacts({
  baseArchivePath,
  baseVersion,
  targetArchivePath,
  targetVersion,
  targetId = 'windows-x64',
  outDir,
  patchBaseUrl = '',
  fullPackageUrl = '',
  maxPatchRatio = DEFAULT_MAX_PATCH_RATIO,
  allowMissingBase = false,
  privateKey = null,
  signingKeyPem = process.env.OPEN_DEEPTUTOR_SIGNING_KEY || '',
  keyFile = path.join(appRoot, '.local/signing-private.pem'),
  publicKeyPath = path.join(appRoot, 'assets/runtime-public.pem'),
  allowNewKey = false,
  refreshSha256Sums = false,
}) {
  if (!targetArchivePath || !(await fileExists(targetArchivePath))) {
    throw new Error(`Target runtime archive not found: ${targetArchivePath}`);
  }
  if (!outDir) {
    throw new Error('outDir is required');
  }
  if (!baseArchivePath || !(await fileExists(baseArchivePath))) {
    if (allowMissingBase) {
      return { skipped: true, reason: 'missing_base' };
    }
    throw new Error(`Base runtime archive not found: ${baseArchivePath}`);
  }

  const cleanBaseVer = String(baseVersion || '').replace(/^v/i, '').trim();
  const cleanTargetVer = String(targetVersion || '').replace(/^v/i, '').trim();
  if (!cleanBaseVer || !cleanTargetVer || cleanBaseVer === cleanTargetVer) {
    if (allowMissingBase) {
      return { skipped: true, reason: 'invalid_or_same_version' };
    }
    throw new Error(`Invalid version pair for delta patch: base=${baseVersion}, target=${targetVersion}`);
  }

  const baseBuf = await readFile(baseArchivePath);
  const targetBuf = await readFile(targetArchivePath);
  if (baseBuf.length === 0 || targetBuf.length === 0) {
    if (allowMissingBase) {
      return { skipped: true, reason: 'empty_archive' };
    }
    throw new Error('Base or target runtime archive is empty');
  }

  const patchResult = createDeltaPatch(baseBuf, targetBuf);

  // Strict round-trip verification before publishing any delta file.
  const reconstructed = applyDeltaPatch(baseBuf, patchResult.compressed, {
    expectedBaseSha256: patchResult.baseSha256,
    expectedTargetSha256: patchResult.targetSha256,
  });
  if (!reconstructed.equals(targetBuf)) {
    throw new Error('Delta patch round-trip verification failed: reconstructed bytes differ from target');
  }

  const patchRatio = targetBuf.length > 0 ? patchResult.compressedSize / targetBuf.length : 1;
  if (Number.isFinite(maxPatchRatio) && maxPatchRatio > 0 && patchRatio > maxPatchRatio) {
    return {
      skipped: true,
      reason: 'patch_too_large',
      patchRatio: Number(patchRatio.toFixed(4)),
      patchBytes: patchResult.compressedSize,
      targetBytes: targetBuf.length,
    };
  }

  const cleanTargetId = String(targetId || 'windows-x64').trim();
  const deltaFileName = `Lucern-Delta-v${cleanBaseVer}-to-v${cleanTargetVer}-${cleanTargetId}.delta`;
  const manifestFileName = `${deltaFileName}.json`;
  const cleanBaseUrl = String(patchBaseUrl || '').trim().replace(/\/+$/, '');
  const resolvedPatchUrl = cleanBaseUrl ? `${cleanBaseUrl}/${deltaFileName}` : '';
  const resolvedFullUrl =
    String(fullPackageUrl || '').trim() ||
    (cleanBaseUrl ? `${cleanBaseUrl}/${path.basename(targetArchivePath)}` : '');

  const unsignedManifest = createDeltaManifest({
    baseVersion: cleanBaseVer,
    targetVersion: cleanTargetVer,
    patchResult,
    patchUrl: resolvedPatchUrl,
    fullPackageUrl: resolvedFullUrl,
    fullPackageFilename: path.basename(targetArchivePath),
  });

  const { privateKey: signingKey, publicKey } = await resolveSigningIdentity({
    privateKey,
    signingKeyPem,
    keyFile,
    publicKeyPath,
    allowNewKey,
  });

  const signature = sign(null, Buffer.from(canonicalDeltaManifest(unsignedManifest)), signingKey).toString('base64');
  const signedManifest = validateDeltaManifest({
    ...unsignedManifest.toJSON(),
    signature,
  });
  verifyDeltaManifestSignature(signedManifest, publicKey);

  const resolvedOutDir = path.resolve(outDir);
  await mkdir(resolvedOutDir, { recursive: true });
  const deltaPath = path.join(resolvedOutDir, deltaFileName);
  const manifestPath = path.join(resolvedOutDir, manifestFileName);

  await atomicWriteFile(deltaPath, patchResult.compressed);
  await atomicWriteFile(manifestPath, JSON.stringify(signedManifest, null, 2) + '\n');

  let sha256SumsPath = '';
  if (refreshSha256Sums) {
    sha256SumsPath = await refreshSha256SumsInOutDir(resolvedOutDir);
  }

  return {
    skipped: false,
    deltaPath,
    manifestPath,
    deltaFileName,
    manifestFileName,
    baseVersion: cleanBaseVer,
    targetVersion: cleanTargetVer,
    baseBytes: baseBuf.length,
    targetBytes: targetBuf.length,
    patchBytes: patchResult.compressedSize,
    patchRatio: Number(patchRatio.toFixed(4)),
    savingsRatio: patchResult.stats.savingsRatio,
    manifest: signedManifest,
    sha256SumsPath,
  };
}

function parseCliArgs(argv) {
  const opts = {
    selectPreviousFrom: '',
    currentTag: '',
    baseArchive: '',
    baseVersion: '',
    targetArchive: '',
    targetVersion: '',
    targetId: 'windows-x64',
    outDir: path.resolve('out'),
    patchBaseUrl: '',
    fullPackageUrl: '',
    maxPatchRatio: DEFAULT_MAX_PATCH_RATIO,
    allowMissingBase: false,
    refreshSha256Sums: false,
    allowNewKey: false,
    keyFile: path.join(appRoot, '.local/signing-private.pem'),
    publicKeyPath: path.join(appRoot, 'assets/runtime-public.pem'),
  };

  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) {
        throw new Error(`Missing value for CLI argument ${flag}`);
      }
      return argv[++i];
    };
    if (flag === '--select-previous-from') opts.selectPreviousFrom = next();
    else if (flag === '--current-tag') opts.currentTag = next();
    else if (flag === '--base-archive') opts.baseArchive = next();
    else if (flag === '--base-version') opts.baseVersion = next();
    else if (flag === '--target-archive') opts.targetArchive = next();
    else if (flag === '--target-version') opts.targetVersion = next();
    else if (flag === '--target-id') opts.targetId = next();
    else if (flag === '--out-dir') opts.outDir = next();
    else if (flag === '--patch-base-url') opts.patchBaseUrl = next();
    else if (flag === '--full-package-url') opts.fullPackageUrl = next();
    else if (flag === '--max-patch-ratio') {
      opts.maxPatchRatio = Number(next());
      if (!Number.isFinite(opts.maxPatchRatio)) {
        throw new Error('Invalid --max-patch-ratio value');
      }
    }
    else if (flag === '--key-file') opts.keyFile = next();
    else if (flag === '--public-key') opts.publicKeyPath = next();
    else if (flag === '--allow-missing-base') opts.allowMissingBase = true;
    else if (flag === '--refresh-sha256sums') opts.refreshSha256Sums = true;
    else if (flag === '--new-key') opts.allowNewKey = true;
  }
  return opts;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseCliArgs(process.argv.slice(2));
  if (opts.selectPreviousFrom) {
    const raw = JSON.parse(await readFile(opts.selectPreviousFrom, 'utf8'));
    const selected = selectPreviousReleaseRuntimeAsset(raw, opts.currentTag, opts.targetId);
    if (selected) {
      console.log(JSON.stringify(selected));
    }
    process.exit(0);
  }

  const result = await buildDeltaReleaseArtifacts({
    baseArchivePath: opts.baseArchive,
    baseVersion: opts.baseVersion,
    targetArchivePath: opts.targetArchive,
    targetVersion: opts.targetVersion,
    targetId: opts.targetId,
    outDir: opts.outDir,
    patchBaseUrl: opts.patchBaseUrl,
    fullPackageUrl: opts.fullPackageUrl,
    maxPatchRatio: opts.maxPatchRatio,
    allowMissingBase: opts.allowMissingBase,
    refreshSha256Sums: opts.refreshSha256Sums,
    allowNewKey: opts.allowNewKey,
    keyFile: opts.keyFile,
    publicKeyPath: opts.publicKeyPath,
  });

  if (result.skipped) {
    console.log(
      `[build-delta-patch] Skipped (${result.reason})` +
        (result.patchRatio !== undefined ? ` ratio=${(result.patchRatio * 100).toFixed(1)}%` : ''),
    );
  } else {
    const patchMiB = (result.patchBytes / 1048576).toFixed(2);
    const targetMiB = (result.targetBytes / 1048576).toFixed(2);
    console.log(
      `[build-delta-patch] Generated ${result.deltaFileName} (${patchMiB} MiB vs ${targetMiB} MiB full, ` +
        `saved ${(result.savingsRatio * 100).toFixed(1)}%) and signed ${result.manifestFileName}`,
    );
  }
}
