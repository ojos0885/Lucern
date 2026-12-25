import { existsSync } from 'node:fs';
import path from 'node:path';

export const STORE_SENTINEL_FILE = 'store-package.json';

export const STORE_PACKAGE_IDENTITY = Object.freeze({
  name: 'Lucern.Lucern',
  publisher: 'CN=84D522DE-3B74-497D-A862-76C845A8612C',
  publisherDisplayName: 'Lucern',
  displayName: 'Lucern',
  storeId: '9N7ZX955WHC1',
  appId: 'Lucern',
});

/** Official Microsoft Store URI to jump directly to Downloads & Updates. */
export const STORE_UPDATES_URI = 'ms-windows-store://downloadsandupdates';
export const STORE_PRODUCT_URI = `ms-windows-store://pdp/?productid=${STORE_PACKAGE_IDENTITY.storeId}`;

/**
 * Detect whether the Windows desktop shell is running from a Microsoft Store
 * MSIX package (either via Electron's windowsStore flag or our packaged
 * resources/store-package.json sentinel).
 */
export function isStorePackage({
  platform = process.platform,
  isPackaged = false,
  resourcesPath = '',
  windowsStore = Boolean(process.windowsStore),
  env = process.env,
  exists = existsSync,
} = {}) {
  if (platform !== 'win32') return false;
  if (windowsStore) return true;
  if (String(env?.LUCERN_STORE_MANAGED || '').trim() === '1') return true;
  if (isPackaged && resourcesPath) {
    try {
      return Boolean(exists(path.join(resourcesPath, STORE_SENTINEL_FILE)));
    } catch {
      return false;
    }
  }
  return false;
}

/**
 * Compute desktop update capabilities exposed to the web renderer.
 * Microsoft Store Policy 10.2.4/10.2.5 forbids Store-distributed MSIX packages
 * from downloading or executing out-of-band code updates; updates are delivered
 * exclusively by Microsoft Store.
 */
export function resolveUpdateCapabilities({
  platform = process.platform,
  arch = process.arch,
  shellVersion = '',
  coreVersion = '',
  lastUpdate = null,
  storeManaged = false,
} = {}) {
  const managed = Boolean(storeManaged);
  return {
    mode: 'bundled',
    platform,
    arch,
    shellVersion,
    coreVersion,
    runtimeHotSwitch: !managed,
    silentInstaller: platform === 'win32' && !managed,
    canDiscardUpdate: !managed,
    rangeDownload: !managed,
    deltaPatch: !managed,
    storeManaged: managed,
    storeUpdatesUri: managed ? STORE_UPDATES_URI : null,
    lastUpdate,
  };
}

/**
 * Microsoft Store requires 4-part MSIX versions where the 4th segment is 0
 * (reserved by Store infrastructure). E.g. "1.3.1" -> "1.3.1.0".
 */
export function toMsixVersion(version) {
  const match = /^\s*v?(\d+)\.(\d+)(?:\.(\d+))?/.exec(String(version || ''));
  if (!match) return '0.0.1.0';
  const major = Number(match[1]);
  const minor = Number(match[2]);
  const patch = match[3] !== undefined ? Number(match[3]) : 0;
  return `${major}.${minor}.${patch}.0`;
}
