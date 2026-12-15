import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import {
  attachContextMenu,
  buildContextMenuTemplate,
  clipboardHasText,
} from '../src/context-menu.mjs';

test('clipboardHasText prefers availableFormats without reading clipboard secret text', () => {
  let readCalled = false;
  const mockClipboard = {
    availableFormats: () => ['text/plain'],
    readText: () => {
      readCalled = true;
      return 'sk-secret';
    },
  };
  assert.equal(clipboardHasText(mockClipboard), true);
  assert.equal(readCalled, false);

  assert.equal(clipboardHasText({ availableFormats: () => ['image/png'] }), false);
  assert.equal(clipboardHasText({ readText: () => 'sk-fallback' }), true);
  assert.equal(clipboardHasText({ readText: () => '' }), false);
});

test('editable password / API key input enables Paste when clipboard has text and disables Cut/Copy', () => {
  const called = [];
  const template = buildContextMenuTemplate(
    {
      isEditable: true,
      inputFieldType: 'password',
      editFlags: {
        canUndo: false,
        canRedo: false,
        canCut: true, // even if true, password fields should disable Cut/Copy
        canCopy: true,
        canPaste: false, // verify clipboardHasText fallback enables Paste
        canDelete: false,
        canSelectAll: true,
      },
    },
    {
      language: 'zh',
      platform: 'win32',
      hasClipboardText: () => true,
      actions: {
        paste: () => called.push('paste'),
        selectAll: () => called.push('selectAll'),
      },
    },
  );

  const byLabel = new Map(template.filter((item) => item.label).map((item) => [item.label, item]));
  assert.equal(byLabel.get('粘贴')?.enabled, true);
  assert.equal(byLabel.get('粘贴')?.accelerator, 'CmdOrCtrl+V');
  assert.equal(byLabel.get('粘贴')?.registerAccelerator, false);
  assert.equal(byLabel.get('剪切')?.enabled, false);
  assert.equal(byLabel.get('复制')?.enabled, false);
  assert.equal(byLabel.get('全选')?.enabled, true);
  assert.equal(byLabel.has('粘贴为纯文本'), false);

  byLabel.get('粘贴').click();
  byLabel.get('全选').click();
  assert.deepEqual(called, ['paste', 'selectAll']);
});

test('editable plain text input includes Paste as Plain Text and respects English locale & macOS redo accelerator', () => {
  const template = buildContextMenuTemplate(
    {
      isEditable: true,
      inputFieldType: 'plainText',
      editFlags: {
        canUndo: true,
        canRedo: true,
        canCut: true,
        canCopy: true,
        canPaste: true,
        canDelete: true,
        canSelectAll: true,
      },
    },
    {
      language: 'en',
      platform: 'darwin',
      actions: {
        pasteAndMatchStyle: () => {},
      },
    },
  );

  const byLabel = new Map(template.filter((item) => item.label).map((item) => [item.label, item]));
  assert.equal(byLabel.get('Redo')?.accelerator, 'Cmd+Shift+Z');
  assert.equal(byLabel.get('Cut')?.enabled, true);
  assert.equal(byLabel.get('Copy')?.enabled, true);
  assert.equal(byLabel.get('Paste')?.enabled, true);
  assert.equal(byLabel.get('Paste as Plain Text')?.enabled, true);
  assert.equal(byLabel.get('Delete')?.enabled, true);
});

test('non-editable selection offers Copy only and empty background shows no menu', () => {
  const selected = buildContextMenuTemplate(
    { isEditable: false, selectionText: '  Lagrange theorem  ', editFlags: { canCopy: true } },
    { language: 'zh' },
  );
  assert.equal(selected.length, 1);
  assert.equal(selected[0].label, '复制');
  assert.equal(selected[0].enabled, true);

  const empty = buildContextMenuTemplate(
    { isEditable: false, selectionText: '   ', editFlags: {} },
    { language: 'zh' },
  );
  assert.deepEqual(empty, []);
});

test('attachContextMenu pops native menu against host window and focuses target webContents before paste', () => {
  const events = [];
  const contents = Object.assign(new EventEmitter(), {
    isDestroyed: () => false,
    focus: () => events.push('focus'),
    paste: () => events.push('paste'),
    copy: () => events.push('copy'),
    cut: () => events.push('cut'),
    undo: () => events.push('undo'),
    redo: () => events.push('redo'),
    delete: () => events.push('delete'),
    selectAll: () => events.push('selectAll'),
  });
  const hostWindow = { id: 'win-1', isDestroyed: () => false };
  let builtTemplate = null;
  let popupOptions = null;

  const Menu = {
    buildFromTemplate(template) {
      builtTemplate = template;
      return {
        popup(opts) {
          popupOptions = opts;
        },
      };
    },
  };
  const clipboard = { availableFormats: () => ['text/plain'] };

  const detach = attachContextMenu(contents, {
    Menu,
    clipboard,
    getWindow: () => hostWindow,
    getLanguage: () => 'zh',
    platform: 'win32',
  });

  contents.emit('context-menu', {}, {
    isEditable: true,
    inputFieldType: 'password',
    editFlags: { canPaste: true, canSelectAll: true },
  });

  assert.equal(popupOptions?.window, hostWindow);
  const pasteItem = builtTemplate.find((item) => item.label === '粘贴');
  assert.ok(pasteItem);
  pasteItem.click();
  assert.deepEqual(events, ['focus', 'paste']);

  // Detach removes listener cleanly
  builtTemplate = null;
  detach();
  contents.emit('context-menu', {}, { isEditable: true, editFlags: { canPaste: true } });
  assert.equal(builtTemplate, null);
});
