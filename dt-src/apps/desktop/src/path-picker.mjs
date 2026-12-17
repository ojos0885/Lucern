/**
 * Strictly read-only native OS directory/file picker IPC handlers (R72 Batch 2.2,
 * hardened for Upstream #3652 & secondary Pop-out windows in Boost #5).
 *
 * Only accepts invocations from the main frame of a trusted local Lucern WebContents
 * (main view or managed secondary pop-out window) running on `contentOrigin`
 * (`http://127.0.0.1:<port>`). Returns either a single chosen absolute path string
 * or `null` when canceled — never performs writes or reads.
 */

import { hasUnsafePathSyntax } from './workspace-file-guard.mjs';

const SAFE_EXT_RE = /^[a-zA-Z0-9]{1,16}$/;

export function sanitizeFileFilters(rawFilters) {
  if (!Array.isArray(rawFilters)) return undefined;
  const cleaned = [];
  for (const item of rawFilters.slice(0, 8)) {
    if (!item || typeof item !== 'object') continue;
    const name = String(item.name || '').trim().slice(0, 80);
    const exts = Array.isArray(item.extensions)
      ? item.extensions
          .map(ext => String(ext || '').trim().replace(/^\./, ''))
          .filter(ext => SAFE_EXT_RE.test(ext))
          .slice(0, 12)
      : [];
    if (name && exts.length > 0) cleaned.push({ name, extensions: exts });
  }
  return cleaned.length > 0 ? cleaned : undefined;
}

export function createPathPickerHandlers({
  getWindow,
  getWindowForSender = null,
  getContent,
  getContentOrigin,
  showOpenDialog,
  isExtraTrustedWebContents = () => false,
  validateDefaultPath = null,
}) {
  function assertTrustedContent(event) {
    const content = getContent();
    const origin = getContentOrigin();
    if (!origin) {
      throw new Error('Untrusted desktop path picker caller');
    }
    const sender = event?.sender;
    const isMainContent = Boolean(content && sender === content && event?.senderFrame === content.mainFrame);
    const isExtraTrusted = Boolean(
      !isMainContent &&
      sender &&
      typeof isExtraTrustedWebContents === 'function' &&
      isExtraTrustedWebContents(sender) &&
      event?.senderFrame === sender.mainFrame,
    );
    const frameUrl = String(event?.senderFrame?.url || '');
    const isLocalOrigin = frameUrl === origin || frameUrl.startsWith(origin + '/');
    if ((!isMainContent && !isExtraTrusted) || !isLocalOrigin) {
      throw new Error('Untrusted desktop path picker caller');
    }
  }

  function resolveSafeWindow(sender) {
    try {
      const preferred = typeof getWindowForSender === 'function' ? getWindowForSender(sender) : null;
      if (preferred && !preferred.isDestroyed?.()) return preferred;
      const win = getWindow?.();
      if (!win || win.isDestroyed?.()) return undefined;
      return win;
    } catch {
      return undefined;
    }
  }

  function sanitizeDefaultPath(rawDefaultPath) {
    if (typeof rawDefaultPath !== 'string' || !rawDefaultPath.trim()) return undefined;
    if (hasUnsafePathSyntax(rawDefaultPath)) return undefined;
    if (typeof validateDefaultPath === 'function') {
      const res = validateDefaultPath(rawDefaultPath);
      return res?.ok ? res.path : undefined;
    }
    return undefined;
  }

  return {
    assertTrustedContent,
    async pickDirectory(event, rawTitleOrOptions) {
      assertTrustedContent(event);
      const win = resolveSafeWindow(event?.sender);
      const rawTitle = typeof rawTitleOrOptions === 'string' ? rawTitleOrOptions : rawTitleOrOptions?.title;
      const defaultPath = typeof rawTitleOrOptions === 'object' ? sanitizeDefaultPath(rawTitleOrOptions?.defaultPath) : undefined;
      const title = typeof rawTitle === 'string' && rawTitle.trim() ? rawTitle.trim().slice(0, 120) : undefined;
      const choice = await showOpenDialog(win, {
        ...(title ? { title } : {}),
        ...(defaultPath ? { defaultPath } : {}),
        properties: ['openDirectory'],
      });
      if (!choice || choice.canceled || !Array.isArray(choice.filePaths) || !choice.filePaths[0]) {
        return null;
      }
      const chosen = String(choice.filePaths[0]);
      if (hasUnsafePathSyntax(chosen)) return null;
      return chosen;
    },

    async pickFile(event, options) {
      assertTrustedContent(event);
      const win = resolveSafeWindow(event?.sender);
      const title =
        options && typeof options.title === 'string' && options.title.trim()
          ? options.title.trim().slice(0, 120)
          : undefined;
      const filters = sanitizeFileFilters(options?.filters);
      const defaultPath = sanitizeDefaultPath(options?.defaultPath);
      const choice = await showOpenDialog(win, {
        ...(title ? { title } : {}),
        ...(filters ? { filters } : {}),
        ...(defaultPath ? { defaultPath } : {}),
        properties: ['openFile'],
      });
      if (!choice || choice.canceled || !Array.isArray(choice.filePaths) || !choice.filePaths[0]) {
        return null;
      }
      const chosen = String(choice.filePaths[0]);
      if (hasUnsafePathSyntax(chosen)) return null;
      return chosen;
    },
  };
}
