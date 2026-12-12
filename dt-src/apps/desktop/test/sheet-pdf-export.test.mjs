import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { createPathPickerHandlers } from '../src/path-picker.mjs';
import { createSheetPdfExportHandler, validateSheetPdfOptions } from '../src/sheet-pdf-export.mjs';

const VALID_PDF = Buffer.from('%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n', 'ascii');
const ORIGIN = 'http://127.0.0.1:41234';

function makeTrustedContext(origin = ORIGIN) {
  const mainFrame = { url: `${origin}/reading/rm_abc12345` };
  const content = { mainFrame };
  const picker = createPathPickerHandlers({
    getWindow: () => ({ id: 'main-win' }),
    getContent: () => content,
    getContentOrigin: () => origin,
    showOpenDialog: async () => ({ canceled: true, filePaths: [] }),
  });
  return {
    mainFrame,
    content,
    trustedEvent: { sender: content, senderFrame: mainFrame },
    assertTrustedContent: picker.assertTrustedContent,
  };
}

function createMockBrowserWindowFactory({
  readyAfterPolls = 1,
  pdfBuffer = VALID_PDF,
  onLoadURL,
  onPrintToPDF,
  windowOpenHandlerCapture,
} = {}) {
  const created = [];
  const factory = winOptions => {
    const contents = new EventEmitter();
    contents.isDestroyed = () => false;
    let pollCount = 0;
    let openHandler = null;
    contents.setWindowOpenHandler = fn => {
      openHandler = fn;
      if (windowOpenHandlerCapture) windowOpenHandlerCapture.push(fn);
    };
    contents.getWindowOpenHandler = () => openHandler;
    contents.executeJavaScript = async () => {
      pollCount += 1;
      return pollCount >= readyAfterPolls;
    };
    contents.printToPDF = async pdfOpts => {
      if (onPrintToPDF) return onPrintToPDF(pdfOpts);
      return pdfBuffer;
    };

    const win = {
      options: winOptions,
      webContents: contents,
      destroyed: false,
      loadedUrls: [],
      isDestroyed() {
        return this.destroyed;
      },
      destroy() {
        this.destroyed = true;
      },
      async loadURL(url) {
        this.loadedUrls.push(url);
        if (onLoadURL) {
          await onLoadURL(url, win, contents);
        }
        contents.emit('did-finish-load');
      },
    };
    created.push(win);
    return win;
  };
  return { factory, created };
}

test('Gate 2: validateSheetPdfOptions enforces strict whitelist and constructs safe local URL', () => {
  const defaults = validateSheetPdfOptions(
    { deckId: 'deck_01ABC', materialId: 'rm_a1b2c3d4e5f6' },
    ORIGIN,
  );
  assert.equal(defaults.pageSize, 'A4');
  assert.equal(defaults.landscape, true);
  assert.equal(defaults.zoomLevel, 'L3');
  assert.equal(defaults.clozeMode, 'none');
  assert.equal(defaults.workspaceId, '');
  assert.deepEqual(defaults.pageIds, []);
  assert.equal(defaults.suggestedFilename, 'knowledge-sheet');
  assert.equal(
    defaults.targetUrl,
    `${ORIGIN}/sheet-print/deck_01ABC?materialId=rm_a1b2c3d4e5f6&zoom=L3&cloze=none&paper=A4&landscape=1&dt_workspace=`,
  );

  const custom = validateSheetPdfOptions(
    {
      deckId: 'deck-99',
      materialId: 'rm_1234567890ab',
      workspaceId: 'ws_physics_01',
      pageIds: ['pg_1', 'pg_2'],
      pageSize: 'A3',
      landscape: false,
      zoomLevel: 'L2',
      clozeMode: 'all',
      suggestedFilename: '力学/核心:图谱*?"<>|\x01..  ',
    },
    ORIGIN,
  );
  assert.equal(
    custom.targetUrl,
    `${ORIGIN}/sheet-print/deck-99?materialId=rm_1234567890ab&zoom=L2&cloze=all&paper=A3&landscape=0&dt_workspace=ws_physics_01&pages=pg_1%2Cpg_2`,
  );
  assert.equal(custom.suggestedFilename, '力学_核心_图谱_______');

  // Filename length cap (80 chars) & fallback for empty/dot/reserved names
  const longName = validateSheetPdfOptions(
    { deckId: 'deck_1234', materialId: 'rm_123456', suggestedFilename: 'a'.repeat(120) },
    ORIGIN,
  );
  assert.equal(longName.suggestedFilename.length, 80);

  for (const weirdName of ['', '   ', '...', '..', 'CON', 'nul']) {
    const res = validateSheetPdfOptions(
      { deckId: 'deck_1234', materialId: 'rm_123456', suggestedFilename: weirdName },
      ORIGIN,
    );
    assert.equal(res.suggestedFilename, 'knowledge-sheet');
  }

  // Non-objects, arrays, and forbidden SSRF/XSS/arbitrary-path options
  for (const badPayload of [
    null,
    undefined,
    'deck_1234',
    42,
    ['deck_1234'],
    { deckId: 'deck_1234', materialId: 'rm_123456', url: 'https://evil.example' },
    { deckId: 'deck_1234', materialId: 'rm_123456', html: '<script>alert(1)</script>' },
    { deckId: 'deck_1234', materialId: 'rm_123456', outputPath: 'C:\\evil.pdf' },
    { deckId: 'deck_1234', materialId: 'rm_123456', savePath: '/tmp/evil.pdf' },
    { deckId: 'deck_1234', materialId: 'rm_123456', unexpected: true },
  ]) {
    assert.throws(() => validateSheetPdfOptions(badPayload, ORIGIN), /Invalid|Forbidden|Unsupported/);
  }

  // Invalid IDs, enums, types, and pageIds limits
  assert.throws(() => validateSheetPdfOptions({ deckId: '../etc', materialId: 'rm_123456' }, ORIGIN), /deckId/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'ab', materialId: 'rm_123456' }, ORIGIN), /deckId/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'bad/id' }, ORIGIN), /materialId/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', workspaceId: 'ws/bad' }, ORIGIN), /workspaceId/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', pageSize: 'Letter' }, ORIGIN), /pageSize/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', landscape: 'true' }, ORIGIN), /landscape/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', zoomLevel: 'L4' }, ORIGIN), /zoomLevel/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', clozeMode: 'partial' }, ORIGIN), /clozeMode/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', pageIds: Array.from({ length: 25 }, (_, i) => `p${i}`) }, ORIGIN), /pageIds/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', pageIds: ['bad/page'] }, ORIGIN), /pageId/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', suggestedFilename: 123 }, ORIGIN), /suggestedFilename/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', cram: 'yes' }, ORIGIN), /cram/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', expandedIds: 'node_1' }, ORIGIN), /expandedIds/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', expandedIds: Array.from({ length: 65 }, (_, i) => `n_${i}`) }, ORIGIN), /expandedIds/);
  assert.throws(() => validateSheetPdfOptions({ deckId: 'deck_1234', materialId: 'rm_123456', expandedIds: ['bad/id'] }, ORIGIN), /expandedId/);

  const cramExport = validateSheetPdfOptions(
    {
      deckId: 'deck_1234',
      materialId: 'rm_123456',
      cram: true,
      expandedIds: ['ks_mot_c_1', 'ks_mot_c_2'],
    },
    ORIGIN,
  );
  assert.equal(cramExport.cram, true);
  assert.deepEqual(cramExport.expandedIds, ['ks_mot_c_1', 'ks_mot_c_2']);
  assert.match(cramExport.targetUrl, /&cram=1&expanded=ks_mot_c_1%2Cks_mot_c_2$/);
});

test('Gate 1: rejects untrusted sender, subframe, or foreign origin before creating window or showing dialog', async () => {
  const ctx = makeTrustedContext();
  const { factory, created } = createMockBrowserWindowFactory();
  let dialogCalled = false;

  const handler = createSheetPdfExportHandler({
    assertTrustedContent: ctx.assertTrustedContent,
    getWindow: () => ({ id: 'main-win' }),
    getContentOrigin: () => ORIGIN,
    showSaveDialog: async () => {
      dialogCalled = true;
      return { canceled: true };
    },
    createBrowserWindow: factory,
  });

  const validOpts = { deckId: 'deck_1234', materialId: 'rm_123456' };

  await assert.rejects(
    () => handler.exportPdf({ sender: {}, senderFrame: ctx.mainFrame }, validOpts),
    /Untrusted/,
  );
  await assert.rejects(
    () => handler.exportPdf({ sender: ctx.content, senderFrame: { url: `${ORIGIN}/iframe` } }, validOpts),
    /Untrusted/,
  );
  await assert.rejects(
    () => handler.exportPdf({ sender: ctx.content, senderFrame: { url: 'https://evil.example/sheet' } }, validOpts),
    /Untrusted/,
  );

  assert.equal(created.length, 0);
  assert.equal(dialogCalled, false);
  assert.equal(handler.isBusy(), false);
});

test('Gate 3: creates sandboxed offscreen BrowserWindow with orientation dimensions, navigation guard, and popup denial', async () => {
  const ctx = makeTrustedContext();
  const capturedPrintOpts = [];
  const { factory, created } = createMockBrowserWindowFactory({
    onPrintToPDF: opts => {
      capturedPrintOpts.push(opts);
      return VALID_PDF;
    },
  });

  const handler = createSheetPdfExportHandler({
    assertTrustedContent: ctx.assertTrustedContent,
    getWindow: () => ({ id: 'main-win' }),
    getContentOrigin: () => ORIGIN,
    showSaveDialog: async () => ({ canceled: true }),
    createBrowserWindow: factory,
    pollIntervalMs: 5,
  });

  const cases = [
    { pageSize: 'A4', landscape: true, width: 1280, height: 905 },
    { pageSize: 'A4', landscape: false, width: 905, height: 1280 },
    { pageSize: 'A3', landscape: true, width: 1680, height: 1188 },
    { pageSize: 'A3', landscape: false, width: 1188, height: 1680 },
  ];

  for (const [idx, c] of cases.entries()) {
    const result = await handler.exportPdf(ctx.trustedEvent, {
      deckId: 'deck_1234',
      materialId: 'rm_123456',
      pageSize: c.pageSize,
      landscape: c.landscape,
    });
    assert.deepEqual(result, { ok: true, canceled: true });

    const win = created[idx];
    assert.equal(win.options.show, false);
    assert.equal(win.options.width, c.width);
    assert.equal(win.options.height, c.height);
    assert.deepEqual(win.options.webPreferences, {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      partition: 'persist:deeptutor',
    });
    assert.equal(win.destroyed, true);
    assert.deepEqual(win.webContents.getWindowOpenHandler()(), { action: 'deny' });

    // Check will-navigate blocks non-contentOrigin URLs and permits contentOrigin routes
    const blockEvent = { prevented: false, preventDefault() { this.prevented = true; } };
    win.webContents.emit('will-navigate', blockEvent, 'https://evil.example/phish');
    assert.equal(blockEvent.prevented, true);

    const samePrefixAttack = { prevented: false, preventDefault() { this.prevented = true; } };
    win.webContents.emit('will-navigate', samePrefixAttack, `${ORIGIN}.evil.example/sheet`);
    assert.equal(samePrefixAttack.prevented, true);

    const allowEvent = { prevented: false, preventDefault() { this.prevented = true; } };
    win.webContents.emit('will-navigate', allowEvent, `${ORIGIN}/sheet-print/deck_1234`);
    assert.equal(allowEvent.prevented, false);

    assert.deepEqual(capturedPrintOpts[idx], {
      printBackground: true,
      preferCSSPageSize: true,
      landscape: c.landscape,
      pageSize: c.pageSize,
      margins: { top: 0, bottom: 0, left: 0, right: 0 },
    });
  }
});

test('Gate 3: fails fast on did-fail-load and render-process-gone and enforces ready timeout', async () => {
  const ctx = makeTrustedContext();

  // 1. did-fail-load rejects immediately without waiting for 15s timeout
  {
    const { factory, created } = createMockBrowserWindowFactory({
      onLoadURL: (_url, _win, contents) => {
        setTimeout(() => contents.emit('did-fail-load', {}, -105, 'ERR_NAME_NOT_RESOLVED', '', true), 10);
        return new Promise(() => {}); // Never resolves on its own
      },
    });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getWindow: () => ({ id: 'main-win' }),
      getContentOrigin: () => ORIGIN,
      showSaveDialog: async () => ({ canceled: true }),
      createBrowserWindow: factory,
      timeoutMs: 15_000,
    });
    const t0 = Date.now();
    await assert.rejects(
      () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' }),
      /failed to load/i,
    );
    assert.ok(Date.now() - t0 < 1000, 'did-fail-load must reject immediately');
    assert.equal(created[0].destroyed, true);
    assert.equal(handler.isBusy(), false);
  }

  // 2. render-process-gone rejects immediately during polling
  {
    const { factory, created } = createMockBrowserWindowFactory({
      readyAfterPolls: 999,
      onLoadURL: (_url, _win, contents) => {
        setTimeout(() => contents.emit('render-process-gone', {}, { reason: 'crashed' }), 20);
      },
    });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getWindow: () => ({ id: 'main-win' }),
      getContentOrigin: () => ORIGIN,
      showSaveDialog: async () => ({ canceled: true }),
      createBrowserWindow: factory,
      timeoutMs: 15_000,
      pollIntervalMs: 5,
    });
    const t0 = Date.now();
    await assert.rejects(
      () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' }),
      /renderer exited unexpectedly/i,
    );
    assert.ok(Date.now() - t0 < 1000, 'render-process-gone must reject immediately');
    assert.equal(created[0].destroyed, true);
    assert.equal(handler.isBusy(), false);
  }

  // 3. Hard timeout if __LUCERN_SHEET_PRINT_READY__ never becomes true
  {
    const { factory, created } = createMockBrowserWindowFactory({
      readyAfterPolls: 9999,
    });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getWindow: () => ({ id: 'main-win' }),
      getContentOrigin: () => ORIGIN,
      showSaveDialog: async () => ({ canceled: true }),
      createBrowserWindow: factory,
      timeoutMs: 60,
      pollIntervalMs: 10,
    });
    await assert.rejects(
      () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' }),
      /timed out/i,
    );
    assert.equal(created[0].destroyed, true);
    assert.equal(handler.isBusy(), false);
  }
});

test('Gate 4: validates %PDF- header, handles save cancel, and writes atomically with temp cleanup', async () => {
  const ctx = makeTrustedContext();
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-sheet-pdf-'));

  try {
    // 1. Invalid / empty PDF output rejected before showSaveDialog
    let saveCalled = false;
    for (const badPdf of [Buffer.alloc(0), Buffer.from('<html>not pdf</html>')]) {
      const { factory, created } = createMockBrowserWindowFactory({ pdfBuffer: badPdf });
      const handler = createSheetPdfExportHandler({
        assertTrustedContent: ctx.assertTrustedContent,
        getWindow: () => ({ id: 'main-win' }),
        getContentOrigin: () => ORIGIN,
        showSaveDialog: async () => {
          saveCalled = true;
          return { canceled: true };
        },
        createBrowserWindow: factory,
        pollIntervalMs: 5,
      });
      await assert.rejects(
        () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' }),
        /invalid or empty/i,
      );
      assert.equal(saveCalled, false);
      assert.equal(created[0].destroyed, true);
    }

    // 2. Atomic write creates target PDF and leaves zero .tmp artifacts
    const targetPdf = path.join(dir, 'physics-sheet.pdf');
    const dialogOptsSeen = [];
    const { factory, created } = createMockBrowserWindowFactory({ readyAfterPolls: 2, pdfBuffer: VALID_PDF });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getWindow: () => ({ id: 'main-win' }),
      getContentOrigin: () => ORIGIN,
      showSaveDialog: async (_win, opts) => {
        dialogOptsSeen.push(opts);
        return { canceled: false, filePath: targetPdf };
      },
      createBrowserWindow: factory,
      pollIntervalMs: 5,
    });

    const result = await handler.exportPdf(ctx.trustedEvent, {
      deckId: 'deck_1234',
      materialId: 'rm_123456',
      suggestedFilename: 'Physics: Mechanics',
    });
    assert.deepEqual(result, { ok: true, canceled: false, filePath: targetPdf });
    assert.deepEqual(dialogOptsSeen[0], {
      defaultPath: 'Physics_ Mechanics.pdf',
      filters: [{ name: 'PDF', extensions: ['pdf'] }],
    });
    assert.deepEqual(await readFile(targetPdf), VALID_PDF);
    assert.deepEqual(await readdir(dir), ['physics-sheet.pdf']);
    assert.equal(created[0].destroyed, true);

    // 3. Failed rename cleans up .tmp file in finally and preserves existing file
    const existingPdf = path.join(dir, 'existing.pdf');
    await writeFile(existingPdf, 'KEEP-ORIGINAL', 'utf8');
    const { open, unlink } = await import('node:fs/promises');
    const { factory: failFactory, created: failCreated } = createMockBrowserWindowFactory({ pdfBuffer: VALID_PDF });
    const failHandler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getWindow: () => ({ id: 'main-win' }),
      getContentOrigin: () => ORIGIN,
      showSaveDialog: async () => ({ canceled: false, filePath: existingPdf }),
      createBrowserWindow: failFactory,
      pollIntervalMs: 5,
      fsOps: {
        open,
        unlink,
        rename: async () => {
          throw new Error('EACCES simulated rename failure');
        },
      },
    });
    await assert.rejects(
      () => failHandler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' }),
      /simulated rename failure/,
    );
    assert.equal(await readFile(existingPdf, 'utf8'), 'KEEP-ORIGINAL');
    assert.deepEqual((await readdir(dir)).filter(f => f.endsWith('.tmp')), []);
    assert.equal(failCreated[0].destroyed, true);
    assert.equal(failHandler.isBusy(), false);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('Gate 5: enforces single-flight lock, quitting guard, and finally release', async () => {
  const ctx = makeTrustedContext();
  let quittingFlag = false;
  let releaseDialog;
  let notifyDialogOpen;
  const dialogOpened = new Promise(resolve => {
    notifyDialogOpen = resolve;
  });

  const { factory, created } = createMockBrowserWindowFactory();
  const handler = createSheetPdfExportHandler({
    assertTrustedContent: ctx.assertTrustedContent,
    getWindow: () => ({ id: 'main-win' }),
    getContentOrigin: () => ORIGIN,
    isQuitting: () => quittingFlag,
    showSaveDialog: async () => {
      notifyDialogOpen();
      return new Promise(resolve => {
        releaseDialog = resolve;
      });
    },
    createBrowserWindow: factory,
    pollIntervalMs: 5,
  });

  const firstExport = handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_1234', materialId: 'rm_123456' });
  await dialogOpened;
  assert.equal(handler.isBusy(), true);

  await assert.rejects(
    () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_5678', materialId: 'rm_123456' }),
    /already in progress/i,
  );
  assert.equal(created.length, 1);

  releaseDialog({ canceled: true });
  const res = await firstExport;
  assert.deepEqual(res, { ok: true, canceled: true });
  assert.equal(handler.isBusy(), false);
  assert.equal(created[0].destroyed, true);

  // Subsequent export succeeds once lock is released
  quittingFlag = true;
  await assert.rejects(
    () => handler.exportPdf(ctx.trustedEvent, { deckId: 'deck_5678', materialId: 'rm_123456' }),
    /shutting down/i,
  );
  assert.equal(created.length, 1);
});

test('Preload and main.mjs expose and register desktop:export-knowledge-sheet-pdf', async () => {
  const preloadSrc = await readFile(new URL('../src/learning-browser-preload.cjs', import.meta.url), 'utf8');
  const mainSrc = await readFile(new URL('../src/main.mjs', import.meta.url), 'utf8');

  assert.match(preloadSrc, /exportKnowledgeSheetPdf\s*:\s*options\s*=>\s*ipcRenderer\.invoke\(\s*'desktop:export-knowledge-sheet-pdf'\s*,\s*options\s*\)/);
  assert.match(mainSrc, /import\s*\{\s*createSheetPdfExportHandler\s*\}\s*from\s*'\.\/sheet-pdf-export\.mjs'/);
  assert.match(mainSrc, /ipcMain\.handle\(\s*'desktop:export-knowledge-sheet-pdf'/);
});

const request = { deckId: 'deck_1234', materialId: 'rm_123456' };
for (const phase of ['load', 'ready', 'printToPDF', 'write']) {
  test(`${phase} deadline disposes the print window and ignores late results`, async () => {
    const ctx = makeTrustedContext();
    let finish;
    const late = new Promise(resolve => { finish = resolve; });
    let saved = 0;
    let published = 0;
    const { factory, created } = createMockBrowserWindowFactory({
      onLoadURL: async (_, win, contents) => {
        if (phase === 'load') await late;
        if (phase === 'ready') contents.executeJavaScript = () => late;
      },
      onPrintToPDF: () => phase === 'printToPDF' ? late : VALID_PDF,
    });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent,
      getContentOrigin: () => ORIGIN,
      createBrowserWindow: factory,
      showSaveDialog: async () => {
        assert.equal(created[0].destroyed, true);
        saved++;
        return { filePath: path.join(os.tmpdir(), 'never-published.pdf') };
      },
      fsOps: {
        open: async () => ({ writeFile: () => late, sync: async () => {}, close: async () => {} }),
        rename: async () => { published++; },
        unlink: async () => {},
      },
      timeoutMs: 40,
    });
    await assert.rejects(handler.exportPdf(ctx.trustedEvent, request), new RegExp(phase + ' timed out'));
    assert.equal(created[0].destroyed, true);
    finish(VALID_PDF);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(saved, phase === 'write' ? 1 : 0);
    assert.equal(published, 0);
  });
}

test('refuses nonlocal, relative and non-PDF save results and propagates page errors', async () => {
  const ctx = makeTrustedContext();
  for (const filePath of ['a.pdf', path.join(os.tmpdir(), 'a.txt'), '\\\\server\\files\\a.pdf', '//server/files/x.pdf', '']) {
    const { factory } = createMockBrowserWindowFactory({
      onLoadURL: (_, win, contents) => {
        if (!filePath) contents.executeJavaScript = async () => 'invalid expandedIds';
      },
    });
    const handler = createSheetPdfExportHandler({
      assertTrustedContent: ctx.assertTrustedContent, getContentOrigin: () => ORIGIN,
      createBrowserWindow: factory, showSaveDialog: async () => ({ filePath }),
      fsOps: { open: () => assert.fail('unexpected filesystem call') },
    });
    await assert.rejects(handler.exportPdf(ctx.trustedEvent, request), filePath ? /path/i : /expandedIds/);
  }
});
