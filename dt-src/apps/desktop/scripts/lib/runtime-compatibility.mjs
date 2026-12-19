import { sign } from 'node:crypto';
import { canonicalManifest, versionAbove, versionParts, verifyManifest } from '../../src/bundles.mjs';

// 1.2.8 fixes hidden/minimized-window false first-paint rollbacks during
// hot-switch, prevents stale hot-switch quarantines from vetoing Setup.exe
// builtIn runtimes, adds native right-click paste menus, and isolates the
// bundled Python environment. Older shells must upgrade via the native installer.
export const MIN_SHELL_VERSION = '1.2.8';
// 1.4.1 introduced ELECTRON_RUN_AS_NODE=1 support across bundles/config/main/runtime.
// Electron-node runtimes omit the standalone node binary and therefore require a >= 1.4.1 shell.
export const ELECTRON_NODE_MIN_SHELL_VERSION = '1.4.1';

export function requiredShell(coreVersion, options = null) {
  const version = versionParts(coreVersion);
  if (!version) throw new Error('Unordered release version');
  const baseline = options?.nodeRuntime === 'electron' ? ELECTRON_NODE_MIN_SHELL_VERSION : MIN_SHELL_VERSION;
  return versionAbove(baseline, coreVersion) ? version.join('.') : baseline;
}

export function sealRuntimeManifest(fields, privateKey) {
  const manifest = { ...fields, minShellVersion: requiredShell(fields.coreVersion, fields) };
  manifest.signature = sign(null, Buffer.from(canonicalManifest(manifest)), privateKey).toString('base64');
  return manifest;
}

export function verifyReleaseManifest(manifest, publicKey, target, version) {
  const verified = verifyManifest(manifest, publicKey, target.arch, target.platform);
  if (verified.coreVersion !== version || verified.minShellVersion !== requiredShell(version, verified)) {
    throw new Error('Missing or inconsistent signed minShellVersion');
  }
  return verified;
}
