import { translate } from './i18n.mjs';

/**
 * Check whether the OS clipboard currently holds pasteable text without
 * copying sensitive credentials (such as API keys) into JS strings when
 * Electron exposes `clipboard.availableFormats()`.
 */
export function clipboardHasText(clipboard) {
  if (!clipboard) return false;
  try {
    if (typeof clipboard.availableFormats === 'function') {
      const formats = clipboard.availableFormats();
      if (Array.isArray(formats)) {
        return formats.some((fmt) => typeof fmt === 'string' && fmt.toLowerCase().startsWith('text/'));
      }
    }
    if (typeof clipboard.readText === 'function') {
      return clipboard.readText().length > 0;
    }
  } catch {
    return false;
  }
  return false;
}

/**
 * Clean selection text defensively so zero-width characters or non-string params
 * never produce phantom empty copy menus or crash on empty states.
 */
function sanitizeSelectionText(raw) {
  if (typeof raw !== 'string') return '';
  return raw.replace(/[\u200B-\u200D\uFEFF]/g, '').trim();
}

/**
 * Build a native OS context menu template for editable inputs (including
 * masked API key / password inputs) and text selections.
 *
 * Hardened against empty/null params, partial Chromium `editFlags` on Windows
 * `WebContentsView`, and special/malformed paths (Upstream #3652).
 */
export function buildContextMenuTemplate(
  params,
  {
    language = 'zh',
    platform = process.platform,
    actions = {},
    hasClipboardText = () => false,
    isLocalLink = () => false,
  } = {},
) {
  if (!params || typeof params !== 'object') return [];
  const editFlags = params.editFlags && typeof params.editFlags === 'object' ? params.editFlags : {};
  const t = (key) => translate(language, key);
  const isEditable = Boolean(params.isEditable);
  const selectionText = sanitizeSelectionText(params.selectionText);

  if (isEditable) {
    const isPassword = params.inputFieldType === 'password';
    let clipboardTextPresent = false;
    try {
      clipboardTextPresent = Boolean(hasClipboardText());
    } catch {
      clipboardTextPresent = false;
    }
    const canPaste = Boolean(editFlags.canPaste || clipboardTextPresent);
    const canCut = isPassword ? false : Boolean(editFlags.canCut || (selectionText.length > 0 && editFlags.canDelete !== false));
    const canCopy = isPassword ? false : Boolean(editFlags.canCopy || selectionText.length > 0);
    const redoAccelerator = platform === 'darwin' ? 'Cmd+Shift+Z' : 'CmdOrCtrl+Y';

    const items = [
      {
        label: t('undo'),
        accelerator: 'CmdOrCtrl+Z',
        registerAccelerator: false,
        enabled: Boolean(editFlags.canUndo),
        click: () => actions.undo?.(),
      },
      {
        label: t('redo'),
        accelerator: redoAccelerator,
        registerAccelerator: false,
        enabled: Boolean(editFlags.canRedo),
        click: () => actions.redo?.(),
      },
      { type: 'separator' },
      {
        label: t('cut'),
        accelerator: 'CmdOrCtrl+X',
        registerAccelerator: false,
        enabled: canCut,
        click: () => actions.cut?.(),
      },
      {
        label: t('contextCopy'),
        accelerator: 'CmdOrCtrl+C',
        registerAccelerator: false,
        enabled: canCopy,
        click: () => actions.copy?.(),
      },
      {
        label: t('paste'),
        accelerator: 'CmdOrCtrl+V',
        registerAccelerator: false,
        enabled: canPaste,
        click: () => actions.paste?.(),
      },
    ];

    if (!isPassword && typeof actions.pasteAndMatchStyle === 'function') {
      items.push({
        label: t('pastePlainText'),
        accelerator: 'CmdOrCtrl+Shift+V',
        registerAccelerator: false,
        enabled: canPaste,
        click: () => actions.pasteAndMatchStyle?.(),
      });
    }

    items.push(
      {
        label: t('contextDelete'),
        enabled: Boolean(editFlags.canDelete || selectionText.length > 0),
        click: () => actions.delete?.(),
      },
      { type: 'separator' },
      {
        label: t('selectAll'),
        accelerator: 'CmdOrCtrl+A',
        registerAccelerator: false,
        enabled: editFlags.canSelectAll !== false,
        click: () => actions.selectAll?.(),
      },
    );

    return items;
  }

  const items = [];
  if (selectionText.length > 0) {
    items.push({
      label: t('contextCopy'),
      accelerator: 'CmdOrCtrl+C',
      registerAccelerator: false,
      enabled: editFlags.canCopy !== false,
      click: () => actions.copy?.(),
    });
  }

  const linkURL = typeof params.linkURL === 'string' ? params.linkURL.trim() : '';
  if (linkURL && typeof actions.openInPopout === 'function') {
    let local = false;
    try {
      local = Boolean(isLocalLink(linkURL));
    } catch {
      local = false;
    }
    if (local) {
      if (items.length > 0) items.push({ type: 'separator' });
      items.push({
        label: t('openInPopout'),
        enabled: true,
        click: () => actions.openInPopout(linkURL),
      });
    }
  }

  return items;
}

/**
 * Attach native right-click Cut/Copy/Paste/Select All support to any Electron
 * WebContents (including WebContentsView child views on Windows where
 * `Menu.setApplicationMenu(null)` is active).
 */
export function attachContextMenu(
  contents,
  {
    Menu,
    clipboard,
    getWindow,
    getLanguage = () => 'zh',
    platform = process.platform,
    isLocalLink,
    openInPopout,
  } = {},
) {
  if (!contents?.on || !Menu?.buildFromTemplate) return () => {};

  const invoke = (method) => () => {
    try {
      if (contents.isDestroyed?.()) return;
      contents.focus?.();
      contents[method]?.();
    } catch {
      // Ignore transient focus/selection race during menu execution.
    }
  };

  const actions = {
    undo: invoke('undo'),
    redo: invoke('redo'),
    cut: invoke('cut'),
    copy: invoke('copy'),
    paste: invoke('paste'),
    pasteAndMatchStyle: typeof contents.pasteAndMatchStyle === 'function' ? invoke('pasteAndMatchStyle') : undefined,
    delete: invoke('delete'),
    selectAll: invoke('selectAll'),
    ...(typeof openInPopout === 'function' ? { openInPopout: (url) => { try { openInPopout(url); } catch {} } } : {}),
  };

  const onContextMenu = (_event, params) => {
    if (contents.isDestroyed?.()) return;
    let language = 'zh';
    try {
      language = getLanguage?.() ?? 'zh';
    } catch {
      language = 'zh';
    }
    const template = buildContextMenuTemplate(params, {
      language,
      platform,
      actions,
      hasClipboardText: () => clipboardHasText(clipboard),
      isLocalLink,
    });
    if (!template.length) return;
    try {
      const menu = Menu.buildFromTemplate(template);
      let hostWindow = null;
      try {
        hostWindow = getWindow?.();
      } catch {
        hostWindow = null;
      }
      if (hostWindow && !hostWindow.isDestroyed?.()) {
        menu?.popup?.({ window: hostWindow });
      } else {
        menu?.popup?.();
      }
    } catch {
      // Never crash renderer interaction if native menu popup fails during window transition.
    }
  };

  contents.on('context-menu', onContextMenu);
  return () => {
    contents.removeListener?.('context-menu', onContextMenu);
  };
}
