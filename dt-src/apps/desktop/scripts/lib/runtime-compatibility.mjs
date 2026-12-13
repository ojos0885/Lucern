import { sign } from 'node:crypto';
import { canonicalManifest, versionAbove, versionParts, verifyManifest } from '../../src/bundles.mjs';

// 1.1.1 fixes the WebContentsView.setVisible(false) first-paint deadlock during
// in-process runtime hot-switch updates, rollbacks, and retries; older shells
// must upgrade through the native installer first. Older checkouts remain buildable.
export const MIN_SHELL_VERSION = '1.1.1';

export function requiredShell(coreVersion) {
  const version = versionParts(coreVersion);
  if (!version) throw new Error('Unordered release version');
  return versionAbove(MIN_SHELL_VERSION, coreVersion) ? version.join('.') : MIN_SHELL_VERSION;
}

export function sealRuntimeManifest(fields, privateKey) {
  const manifest = { ...fields, minShellVersion: requiredShell(fields.coreVersion) };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  return manifest;
}

export function verifyReleaseManifest(manifest, publicKey, target, version) {
  const verified = verifyManifest(manifest, publicKey, target.arch, target.platform);
  if (verified.coreVersion !== version || verified.minShellVersion !== requiredShell(version)) {
    throw new Error('Missing or inconsistent signed minShellVersion');
  }
  return verified;
}
