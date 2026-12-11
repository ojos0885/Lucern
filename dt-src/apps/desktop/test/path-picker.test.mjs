import test from 'node:test';
import assert from 'node:assert/strict';
import { createPathPickerHandlers, sanitizeFileFilters } from '../src/path-picker.mjs';

test('path picker accepts trusted local main-frame caller and returns selected directory/file', async () => {
  const mainFrame = { url: 'http://127.0.0.1:3782/learning/practice' };
  const content = { mainFrame };
  const calls = [];
  const handlers = createPathPickerHandlers({
    getWindow: () => ({ id: 'win-1' }),
    getContent: () => content,
    getContentOrigin: () => 'http://127.0.0.1:3782',
    showOpenDialog: async (_win, opts) => {
      calls.push(opts);
      if (opts.properties.includes('openDirectory')) {
        return { canceled: false, filePaths: ['D:\\Obsidian\\Study'] };
      }
      return { canceled: false, filePaths: ['C:\\Users\\demo\\Zotero\\zotero.sqlite'] };
    },
  });

  const dir = await handlers.pickDirectory({ sender: content, senderFrame: mainFrame }, 'Select Obsidian Vault');
  assert.equal(dir, 'D:\\Obsidian\\Study');
  assert.deepEqual(calls[0].properties, ['openDirectory']);

  const file = await handlers.pickFile(
    { sender: content, senderFrame: mainFrame },
    { title: 'Select Zotero DB', filters: [{ name: 'SQLite', extensions: ['.sqlite', 'db', '../bad'] }] },
  );
  assert.equal(file, 'C:\\Users\\demo\\Zotero\\zotero.sqlite');
  assert.deepEqual(calls[1].properties, ['openFile']);
  assert.deepEqual(calls[1].filters, [{ name: 'SQLite', extensions: ['sqlite', 'db'] }]);
});

test('path picker returns null when canceled and blocks untrusted origins or subframes', async () => {
  const mainFrame = { url: 'http://127.0.0.1:3782/learning/reading' };
  const content = { mainFrame };
  const handlers = createPathPickerHandlers({
    getWindow: () => ({ id: 'win-1' }),
    getContent: () => content,
    getContentOrigin: () => 'http://127.0.0.1:3782',
    showOpenDialog: async () => ({ canceled: true, filePaths: [] }),
  });

  assert.equal(await handlers.pickDirectory({ sender: content, senderFrame: mainFrame }), null);

  await assert.rejects(
    () => handlers.pickDirectory({ sender: content, senderFrame: { url: 'https://evil.example/' } }),
    /Untrusted desktop path picker caller/,
  );
  await assert.rejects(
    () => handlers.pickFile({ sender: {}, senderFrame: mainFrame }),
    /Untrusted desktop path picker caller/,
  );
  assert.equal(sanitizeFileFilters([{ name: 'Bad', extensions: ['../sh'] }]), undefined);
});
