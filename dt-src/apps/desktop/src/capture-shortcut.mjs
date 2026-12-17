/**
 * Global capture shortcut manager with conflict auto-detection, safe rebinding,
 * atomic persistence (`desktop-os-config.json`), and zero-crash fallback.
 */

import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';

export const DEFAULT_CAPTURE_SHORTCUT = 'CommandOrControl+Alt+S';
export const SUGGESTED_CAPTURE_SHORTCUTS = Object.freeze([
  'CommandOrControl+Alt+S',
  'CommandOrControl+Shift+S',
  'CommandOrControl+Alt+A',
  'Alt+Shift+S',
]);

const MODIFIER_MAP = new Map([
  ['ctrl', 'CommandOrControl'],
  ['control', 'CommandOrControl'],
  ['cmdorctrl', 'CommandOrControl'],
  ['commandorcontrol', 'CommandOrControl'],
  ['cmd', 'CommandOrControl'],
  ['command', 'CommandOrControl'],
  ['alt', 'Alt'],
  ['option', 'Alt'],
  ['shift', 'Shift'],
  ['super', 'Super'],
  ['meta', 'Super'],
]);

const MODIFIER_ORDER = ['CommandOrControl', 'Alt', 'Shift', 'Super'];

const ALLOWED_KEYS = new Set([
  ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split(''),
  ...'0123456789'.split(''),
  ...Array.from({ length: 24 }, (_, i) => `F${i + 1}`),
  'Space', 'Tab', 'Insert', 'Delete', 'Home', 'End', 'PageUp', 'PageDown',
  'Up', 'Down', 'Left', 'Right', 'PrintScreen',
]);

/**
 * Normalize and validate an Electron globalShortcut accelerator string.
 * Requires at least one modifier + one non-modifier key so bare keys can never hijack OS typing.
 */
export function normalizeCaptureAccelerator(raw) {
  if (raw === '' || raw === null) return '';
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 64) return null;

  const tokens = trimmed.split('+').map(part => part.trim()).filter(Boolean);
  if (tokens.length < 2 || tokens.length > 4) return null;

  const modifiers = new Set();
  let primaryKey = null;

  for (const token of tokens) {
    const lower = token.toLowerCase();
    const mappedMod = MODIFIER_MAP.get(lower);
    if (mappedMod) {
      modifiers.add(mappedMod);
      continue;
    }
    if (primaryKey !== null) return null; // Multiple primary keys not valid
    const upper = token.length === 1 ? token.toUpperCase() : token;
    const matchedKey = [...ALLOWED_KEYS].find(k => k.toLowerCase() === upper.toLowerCase());
    if (!matchedKey) return null;
    primaryKey = matchedKey;
  }

  if (modifiers.size === 0 || !primaryKey) return null;

  const orderedMods = MODIFIER_ORDER.filter(mod => modifiers.has(mod));
  return [...orderedMods, primaryKey].join('+');
}

/**
 * Format an Electron accelerator into human-friendly display text (e.g. `Ctrl+Alt+S` on Windows).
 */
export function formatShortcutLabel(accelerator, platform = process.platform) {
  if (!accelerator) return '';
  if (platform === 'darwin') {
    return accelerator
      .replace(/CommandOrControl/g, '⌘')
      .replace(/Alt/g, '⌥')
      .replace(/Shift/g, '⇧')
      .replace(/\+/g, '');
  }
  return accelerator.replace(/CommandOrControl/g, 'Ctrl');
}

async function readConfigSafe(configFile) {
  try {
    const parsed = JSON.parse(await readFile(configFile, 'utf8'));
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

async function writeConfigAtomic(configFile, payload) {
  await mkdir(path.dirname(configFile), { recursive: true });
  const tmp = `${configFile}.tmp`;
  await writeFile(tmp, JSON.stringify(payload, null, 2) + '\n', { mode: 0o600 });
  await rename(tmp, configFile);
}

/**
 * Create a global shortcut controller with conflict detection and persistent rebinding.
 */
export function createCaptureShortcutManager({
  globalShortcut,
  configFile,
  onTrigger = () => {},
  onConflict = () => {},
  platform = process.platform,
  defaultShortcut = DEFAULT_CAPTURE_SHORTCUT,
} = {}) {
  let activeAccelerator = null;
  let configuredAccelerator = normalizeCaptureAccelerator(defaultShortcut) || DEFAULT_CAPTURE_SHORTCUT;
  let lastConflict = null;
  let disposed = false;

  function status() {
    return {
      accelerator: configuredAccelerator,
      displayLabel: formatShortcutLabel(configuredAccelerator, platform),
      enabled: Boolean(configuredAccelerator),
      registered: Boolean(activeAccelerator && activeAccelerator === configuredAccelerator),
      conflict: Boolean(lastConflict),
      conflictDetail: lastConflict,
      suggestions: SUGGESTED_CAPTURE_SHORTCUTS
        .filter(item => item !== configuredAccelerator)
        .map(acc => ({ accelerator: acc, label: formatShortcutLabel(acc, platform) })),
    };
  }

  function safeUnregister(accelerator) {
    if (!accelerator || !globalShortcut || typeof globalShortcut.unregister !== 'function') return;
    try {
      globalShortcut.unregister(accelerator);
    } catch {
      // Ignore unregister errors on shutdown.
    }
  }

  function tryRegister(accelerator) {
    if (!accelerator) {
      return { registered: false, conflict: false, reason: 'disabled' };
    }
    if (!globalShortcut || typeof globalShortcut.register !== 'function') {
      return { registered: false, conflict: false, reason: 'unavailable' };
    }
    try {
      // Detect conflict when already registered externally or when OS denies registration
      if (typeof globalShortcut.isRegistered === 'function' && globalShortcut.isRegistered(accelerator) && activeAccelerator !== accelerator) {
        return { registered: false, conflict: true, reason: 'already_registered' };
      }
      const ok = Boolean(globalShortcut.register(accelerator, () => {
        if (!disposed) onTrigger();
      }));
      if (!ok) {
        return { registered: false, conflict: true, reason: 'os_conflict' };
      }
      return { registered: true, conflict: false, reason: '' };
    } catch (error) {
      return {
        registered: false,
        conflict: true,
        reason: 'register_exception',
        detail: error?.message || String(error),
      };
    }
  }

  function buildConflictDetail(accelerator, reason) {
    return {
      accelerator,
      displayLabel: formatShortcutLabel(accelerator, platform),
      reason,
      suggestions: SUGGESTED_CAPTURE_SHORTCUTS
        .filter(item => item !== accelerator)
        .map(acc => ({ accelerator: acc, label: formatShortcutLabel(acc, platform) })),
    };
  }

  function emitConflict(accelerator, reason, { persist = true } = {}) {
    const detail = buildConflictDetail(accelerator, reason);
    if (persist) {
      lastConflict = detail;
    }
    try {
      onConflict(detail);
    } catch {
      // Non-fatal UI notification failure.
    }
    return detail;
  }

  async function init() {
    if (disposed) return status();
    if (configFile) {
      const cfg = await readConfigSafe(configFile);
      if (Object.hasOwn(cfg, 'captureShortcut')) {
        const normalized = normalizeCaptureAccelerator(cfg.captureShortcut);
        if (normalized !== null) {
          configuredAccelerator = normalized;
        }
      }
    }

    if (!configuredAccelerator) {
      activeAccelerator = null;
      lastConflict = null;
      return status();
    }

    const res = tryRegister(configuredAccelerator);
    if (res.registered) {
      activeAccelerator = configuredAccelerator;
      lastConflict = null;
    } else {
      activeAccelerator = null;
      if (res.conflict) {
        emitConflict(configuredAccelerator, res.reason);
      }
    }
    return status();
  }

  async function setShortcut(rawAccelerator) {
    if (disposed) return { ok: false, error: 'disposed', ...status() };
    const normalized = normalizeCaptureAccelerator(rawAccelerator);
    if (normalized === null) {
      return { ok: false, error: 'invalid_accelerator', ...status() };
    }

    const previousConfigured = configuredAccelerator;
    const previousActive = activeAccelerator;

    // Disable shortcut cleanly
    if (normalized === '') {
      if (previousActive) safeUnregister(previousActive);
      activeAccelerator = null;
      configuredAccelerator = '';
      lastConflict = null;
      if (configFile) {
        const existing = await readConfigSafe(configFile);
        await writeConfigAtomic(configFile, { ...existing, captureShortcut: '' });
      }
      return { ok: true, previousAccelerator: previousConfigured, ...status() };
    }

    // No-op when already registered with same accelerator
    if (normalized === previousActive && normalized === previousConfigured) {
      lastConflict = null;
      return { ok: true, previousAccelerator: previousConfigured, ...status() };
    }

    // Unregister previous before attempting new (some OSes conflict overlapping combos); rollback on failure!
    if (previousActive) {
      safeUnregister(previousActive);
      activeAccelerator = null;
    }

    const res = tryRegister(normalized);
    if (!res.registered) {
      // Roll back previous working binding so user is never left broken on conflict
      let rolledBack = false;
      if (previousActive) {
        const restored = tryRegister(previousActive);
        if (restored.registered) {
          activeAccelerator = previousActive;
          rolledBack = true;
        }
      }
      // Only persist conflict state on the manager if no working shortcut remains active;
      // still emit & return the conflict detail for the failed rebind attempt.
      const attemptConflict = res.conflict
        ? emitConflict(normalized, res.reason, { persist: !rolledBack })
        : null;
      return {
        ...status(),
        ok: false,
        error: res.conflict ? 'shortcut_conflict' : res.reason,
        conflict: Boolean(res.conflict),
        conflictDetail: attemptConflict,
        conflictAccelerator: normalized,
        previousAccelerator: previousConfigured,
      };
    }

    activeAccelerator = normalized;
    configuredAccelerator = normalized;
    lastConflict = null;
    if (configFile) {
      const existing = await readConfigSafe(configFile);
      await writeConfigAtomic(configFile, { ...existing, captureShortcut: normalized });
    }
    return { ok: true, previousAccelerator: previousConfigured, ...status() };
  }

  function dispose() {
    disposed = true;
    if (activeAccelerator) {
      safeUnregister(activeAccelerator);
      activeAccelerator = null;
    }
  }

  return {
    init,
    setShortcut,
    status,
    dispose,
  };
}
