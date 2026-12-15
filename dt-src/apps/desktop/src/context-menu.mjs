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
 * Build a native OS context menu template for editable inputs (including
 * masked API key / password inputs) and text selections.
 *
 * Returns an empty array for non-editable empty areas so background clicks
 * stay quiet, and respects custom web `contextmenu` handlers (Chromium does
 * not emit Electron's `context-menu` event when a page calls `preventDefault()`).
 */
export function buildContextMenuTemplate(
  params,
  {
    language = 'zh',
    platform = process.platform,
    actions = {},
    hasClipboardText = () => false,
  } = {},
) {
  const editFlags = params?.editFlags ?? {};
  const t = (key) => translate(language, key);
  const isEditable = Boolean(params?.isEditable);

  if (isEditable) {
    const isPassword = params?.inputFieldType === 'password';
    const canPaste = Boolean(editFlags.canPaste || hasClipboardText());
    const canCut = isPassword ? false : Boolean(editFlags.canCut);
    const canCopy = isPassword ? false : Boolean(editFlags.canCopy);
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
        enabled: Boolean(editFlags.canDelete),
        click: () => actions.delete?.(),
      },
      { type: 'separator' },
      {
        label: t('selectAll'),
        accelerator: 'CmdOrCtrl+A',
        registerAccelerator: false,
        enabled: Boolean(editFlags.canSelectAll),
        click: () => actions.selectAll?.(),
      },
    );

    return items;
  }

  const selectionText = typeof params?.selectionText === 'string' ? params.selectionText.trim() : '';
  if (selectionText.length > 0) {
    return [
      {
        label: t('contextCopy'),
        accelerator: 'CmdOrCtrl+C',
        registerAccelerator: false,
        enabled: editFlags.canCopy !== false,
        click: () => actions.copy?.(),
      },
    ];
  }

  return [];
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
  } = {},
) {
  if (!contents?.on || !Menu?.buildFromTemplate) return () => {};

  const invoke = (method) => () => {
    if (contents.isDestroyed?.()) return;
    contents.focus?.();
    contents[method]?.();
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
  };

  const onContextMenu = (_event, params) => {
    if (contents.isDestroyed?.()) return;
    const template = buildContextMenuTemplate(params, {
      language: getLanguage?.() ?? 'zh',
      platform,
      actions,
      hasClipboardText: () => clipboardHasText(clipboard),
    });
    if (!template.length) return;
    const menu = Menu.buildFromTemplate(template);
    const hostWindow = getWindow?.();
    if (hostWindow && !hostWindow.isDestroyed?.()) {
      menu?.popup?.({ window: hostWindow });
    } else {
      menu?.popup?.();
    }
  };

  contents.on('context-menu', onContextMenu);
  return () => {
    contents.removeListener?.('context-menu', onContextMenu);
  };
}
