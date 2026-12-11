/**
 * Memory-only deep-link handoff for ``lucern://setup?...`` URIs.
 *
 * Security invariants:
 * - Captured URIs are registered with ``registerLogSecret`` immediately.
 * - URIs stay strictly in main-process RAM (never appended to renderer URLs,
 *   browser history, or disk logs).
 * - Delivery occurs only over IPC (``desktop:setup-handoff`` push +
 *   trusted ``desktop:consume-setup-handoff`` invoke).
 */

import path from 'node:path';
import { registerLogSecret } from './log-redactor.mjs';

const MAX_SETUP_URI_LENGTH = 32768;

/**
 * Extract and validate a ``lucern://setup?...`` deep-link URI from a string or argv array.
 */
export function extractLucernSetupUri(input) {
  const candidates = Array.isArray(input) ? input : [input];
  for (const rawItem of candidates) {
    if (typeof rawItem !== 'string') continue;
    const trimmed = rawItem.trim();
    if (!trimmed || trimmed.length > MAX_SETUP_URI_LENGTH) continue;
    if (/[\r\n\s]/.test(trimmed)) continue;
    if (!trimmed.toLowerCase().startsWith('lucern://')) continue;
    try {
      const parsed = new URL(trimmed);
      if (parsed.protocol !== 'lucern:' || parsed.hostname.toLowerCase() !== 'setup') {
        continue;
      }
      const dataParam = parsed.searchParams.get('d');
      if (!dataParam || !/^[A-Za-z0-9_-]+$/.test(dataParam)) {
        continue;
      }
      return trimmed;
    } catch {
      continue;
    }
  }
  return null;
}

/**
 * Safely register ``lucern://`` as the OS protocol handler without blocking startup.
 */
export function registerLucernProtocolClient(app, processObj = process) {
  if (!app || typeof app.setAsDefaultProtocolClient !== 'function') return false;
  try {
    if (processObj?.defaultApp && Array.isArray(processObj.argv) && processObj.argv.length >= 2) {
      return Boolean(
        app.setAsDefaultProtocolClient('lucern', processObj.execPath, [
          path.resolve(processObj.argv[1]),
        ]),
      );
    }
    return Boolean(app.setAsDefaultProtocolClient('lucern'));
  } catch {
    return false;
  }
}

/**
 * Create a memory-only deep-link handoff bridge for Electron main/attached shells.
 */
export function createSetupHandoffBridge({
  registerSecret = registerLogSecret,
  getTargetWebContents = () => null,
  focusWindow = () => {},
} = {}) {
  let pendingUri = null;
  const attachedContents = new WeakSet();

  function registerUriSecrets(uri) {
    try {
      registerSecret(uri);
      const parsed = new URL(uri);
      const d = parsed.searchParams.get('d');
      if (d && d.length >= 6) registerSecret(d);
    } catch {
      // Best-effort secret registration; uri itself is already handled above.
    }
  }

  function flushToWebContents(contents) {
    if (!pendingUri || !contents || contents.isDestroyed?.()) return false;
    try {
      contents.send('desktop:setup-handoff', pendingUri);
      return true;
    } catch {
      return false;
    }
  }

  function attachWebContents(contents) {
    if (!contents || attachedContents.has(contents) || typeof contents.on !== 'function') {
      return;
    }
    attachedContents.add(contents);
    contents.on('did-finish-load', () => {
      flushToWebContents(contents);
    });
  }

  function captureUri(input) {
    const uri = extractLucernSetupUri(input);
    if (!uri) return null;
    registerUriSecrets(uri);
    pendingUri = uri;
    try {
      focusWindow();
    } catch {
      // Window focus is best-effort.
    }
    const target = getTargetWebContents();
    if (target && !target.isDestroyed?.() && !target.isLoading?.()) {
      flushToWebContents(target);
    }
    return uri;
  }

  function consumePendingUri() {
    const uri = pendingUri;
    pendingUri = null;
    return uri;
  }

  function peekPendingUri() {
    return pendingUri;
  }

  return {
    captureUri,
    attachWebContents,
    flushToWebContents,
    consumePendingUri,
    peekPendingUri,
  };
}
