import { randomUUID } from 'node:crypto';
import { open, rename, unlink } from 'node:fs/promises';
import path from 'node:path';

const ID_RE = /^[A-Za-z0-9_-]{4,64}$/;
const WORKSPACE_ID_RE = /^[A-Za-z0-9_-]{0,128}$/;
const PAGE_ID_RE = /^[A-Za-z0-9_-]{1,48}$/;
const EXPANDED_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
const ALLOWED_PAGE_SIZES = new Set(['A4', 'A3']);
const ALLOWED_ZOOM_LEVELS = new Set(['L1', 'L2', 'L3']);
const ALLOWED_CLOZE_MODES = new Set(['none', 'formulas', 'redlines', 'all']);
const FORBIDDEN_OPTION_KEYS = new Set(['url', 'html', 'outputPath', 'savePath']);
const ALLOWED_OPTION_KEYS = new Set([
  'deckId',
  'materialId',
  'workspaceId',
  'pageIds',
  'pageSize',
  'landscape',
  'zoomLevel',
  'clozeMode',
  'cram',
  'expandedIds',
  'suggestedFilename',
]);
const WINDOWS_RESERVED_NAME_RE = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;
const DEFAULT_POLL_INTERVAL_MS = 50;
const DEFAULT_TIMEOUT_MS = 15_000;

function sanitizeSuggestedFilename(raw) {
  if (raw === undefined) return 'knowledge-sheet';
  if (typeof raw !== 'string') {
    throw new Error('Invalid suggestedFilename: expected a string.');
  }
  const cleaned = raw
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    .replace(/[. ]+$/g, '')
    .slice(0, 80)
    .replace(/[. ]+$/g, '');
  if (!cleaned || cleaned === '.' || cleaned === '..' || WINDOWS_RESERVED_NAME_RE.test(cleaned)) {
    return 'knowledge-sheet';
  }
  return cleaned;
}

function normalizeContentOrigin(contentOrigin) {
  if (typeof contentOrigin !== 'string' || !contentOrigin) {
    throw new Error('Desktop content origin is unavailable.');
  }
  let parsed;
  try {
    parsed = new URL(contentOrigin);
  } catch {
    throw new Error('Invalid desktop content origin.');
  }
  if ((parsed.protocol !== 'http:' && parsed.protocol !== 'https:') || parsed.origin !== contentOrigin) {
    throw new Error('Invalid desktop content origin.');
  }
  return parsed.origin;
}

export function validateSheetPdfOptions(options, contentOrigin) {
  const origin = normalizeContentOrigin(contentOrigin);

  if (!options || typeof options !== 'object' || Array.isArray(options)) {
    throw new Error('Invalid sheet PDF export options: expected a plain object.');
  }

  for (const key of Object.keys(options)) {
    if (FORBIDDEN_OPTION_KEYS.has(key)) {
      throw new Error(`Forbidden sheet PDF export option: ${key}.`);
    }
    if (!ALLOWED_OPTION_KEYS.has(key)) {
      throw new Error(`Unsupported sheet PDF export option: ${key}.`);
    }
  }

  if (typeof options.deckId !== 'string' || !ID_RE.test(options.deckId)) {
    throw new Error('Invalid deckId for sheet PDF export.');
  }
  if (typeof options.materialId !== 'string' || !ID_RE.test(options.materialId)) {
    throw new Error('Invalid materialId for sheet PDF export.');
  }

  let workspaceId = '';
  if (options.workspaceId !== undefined) {
    if (typeof options.workspaceId !== 'string' || !WORKSPACE_ID_RE.test(options.workspaceId)) {
      throw new Error('Invalid workspaceId for sheet PDF export.');
    }
    workspaceId = options.workspaceId;
  }

  let pageIds = [];
  if (options.pageIds !== undefined) {
    if (!Array.isArray(options.pageIds) || options.pageIds.length > 24) {
      throw new Error('Invalid pageIds: expected an array with at most 24 items.');
    }
    for (const pageId of options.pageIds) {
      if (typeof pageId !== 'string' || !PAGE_ID_RE.test(pageId)) {
        throw new Error('Invalid pageId entry in pageIds.');
      }
    }
    pageIds = [...options.pageIds];
  }

  const pageSize = options.pageSize === undefined ? 'A4' : options.pageSize;
  if (typeof pageSize !== 'string' || !ALLOWED_PAGE_SIZES.has(pageSize)) {
    throw new Error('Invalid pageSize: expected A4 or A3.');
  }

  const landscape = options.landscape === undefined ? true : options.landscape;
  if (typeof landscape !== 'boolean') {
    throw new Error('Invalid landscape: expected a boolean.');
  }

  const zoomLevel = options.zoomLevel === undefined ? 'L3' : options.zoomLevel;
  if (typeof zoomLevel !== 'string' || !ALLOWED_ZOOM_LEVELS.has(zoomLevel)) {
    throw new Error('Invalid zoomLevel: expected L1, L2, or L3.');
  }

  const clozeMode = options.clozeMode === undefined ? 'none' : options.clozeMode;
  if (typeof clozeMode !== 'string' || !ALLOWED_CLOZE_MODES.has(clozeMode)) {
    throw new Error('Invalid clozeMode: expected none, formulas, redlines, or all.');
  }

  const cram = options.cram === undefined ? false : options.cram;
  if (typeof cram !== 'boolean') {
    throw new Error('Invalid cram: expected a boolean.');
  }

  let expandedIds = [];
  if (options.expandedIds !== undefined) {
    if (!Array.isArray(options.expandedIds) || options.expandedIds.length > 64) {
      throw new Error('Invalid expandedIds: expected an array with at most 64 items.');
    }
    for (const expandedId of options.expandedIds) {
      if (typeof expandedId !== 'string' || !EXPANDED_ID_RE.test(expandedId)) {
        throw new Error('Invalid expandedId entry in expandedIds.');
      }
    }
    if (new Set(options.expandedIds).size !== options.expandedIds.length) {
      throw new Error('Duplicate expandedIds.');
    }
    expandedIds = [...options.expandedIds];
  }

  const suggestedFilename = sanitizeSuggestedFilename(options.suggestedFilename);

  const targetUrl =
    `${origin}/sheet-print/${encodeURIComponent(options.deckId)}` +
    `?materialId=${encodeURIComponent(options.materialId)}` +
    `&zoom=${zoomLevel}` +
    `&cloze=${clozeMode}` +
    `&paper=${pageSize}` +
    `&landscape=${landscape ? '1' : '0'}` +
    `&dt_workspace=${encodeURIComponent(workspaceId)}` +
    (pageIds.length > 0 ? `&pages=${encodeURIComponent(pageIds.join(','))}` : '') +
    (cram ? '&cram=1' : '') +
    (expandedIds.length > 0 ? `&expanded=${encodeURIComponent(expandedIds.join(','))}` : '');

  return {
    deckId: options.deckId,
    materialId: options.materialId,
    workspaceId,
    pageIds,
    pageSize,
    landscape,
    zoomLevel,
    clozeMode,
    cram,
    expandedIds,
    suggestedFilename,
    targetUrl,
  };
}

function validateLocalPdfPath(value) {
  if (typeof value !== 'string' || !path.isAbsolute(value) || /^[\\/]{2}/.test(value) ||
      /[\x00-\x1f]/.test(value) || path.extname(value).toLowerCase() !== '.pdf' ||
      value.split(/[\\/]/).some(component => component === '..' || component === '.')) {
    throw new Error('Choose a local absolute .pdf path.');
  }
  if (process.platform === 'win32' && (!/^[a-z]:[\\/]/i.test(value) ||
      /[:*?"<>|]/.test(value.slice(2)) || value.slice(3).split(/[\\/]/).some(part =>
        /[. ]$/.test(part) || WINDOWS_RESERVED_NAME_RE.test(part.split('.')[0])))) {
    throw new Error('Invalid local PDF path.');
  }
  return value;
}

async function withDeadline(stage, ms, run) {
  const controller = new AbortController();
  let timer;
  try {
    return await Promise.race([
      new Promise((_, reject) => {
        timer = setTimeout(() => {
          const error = new Error(`Knowledge sheet ${stage} timed out after ${ms}ms.`);
          controller.abort(error);
          reject(error);
        }, ms);
      }),
      Promise.resolve().then(() => run(controller.signal)),
    ]);
  } finally {
    clearTimeout(timer);
  }
}
export function createSheetPdfExportHandler({
  assertTrustedContent,
  getWindow,
  getContentOrigin,
  isQuitting = () => false,
  showSaveDialog,
  createBrowserWindow,
  BrowserWindow,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  loadTimeoutMs = timeoutMs,
  readyTimeoutMs = timeoutMs,
  printTimeoutMs = timeoutMs,
  writeTimeoutMs = timeoutMs,
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  fsOps = { open, rename, unlink },
}) {
  if (typeof assertTrustedContent !== 'function') {
    throw new Error('createSheetPdfExportHandler requires assertTrustedContent.');
  }
  if (typeof getContentOrigin !== 'function') {
    throw new Error('createSheetPdfExportHandler requires getContentOrigin.');
  }
  if (typeof showSaveDialog !== 'function') {
    throw new Error('createSheetPdfExportHandler requires showSaveDialog.');
  }
  const makeBrowserWindow =
    typeof createBrowserWindow === 'function'
      ? createBrowserWindow
      : BrowserWindow
        ? opts => new BrowserWindow(opts)
        : null;
  if (!makeBrowserWindow) {
    throw new Error('createSheetPdfExportHandler requires createBrowserWindow or BrowserWindow.');
  }

  let pdfExportBusy = false;

  async function waitForPrintReady(printWin, contents, targetUrl) {
    let settled = false;
    let aborted = false;
    let timeoutId;
    let pollTimer;
    let rejectFailFast;

    const failFast = new Promise((_, reject) => {
      rejectFailFast = error => {
        if (settled) return;
        settled = true;
        aborted = true;
        clearTimeout(timeoutId);
        clearTimeout(pollTimer);
        reject(error);
      };
    });
    // Prevent unhandled rejection if failFast rejects while caller is cleaning up.
    failFast.catch(() => {});

    const onDidFailLoad = (_event, errorCode, errorDescription, _validatedURL, isMainFrame) => {
      if (isMainFrame === false) return;
      rejectFailFast(
        new Error(
          `Knowledge sheet print view failed to load (${errorCode ?? 'unknown'}: ${errorDescription || 'load error'}).`,
        ),
      );
    };
    const onRenderProcessGone = (_event, details) => {
      rejectFailFast(
        new Error(`Knowledge sheet print renderer exited unexpectedly (${details?.reason ?? 'unknown'}).`),
      );
    };

    contents.on?.('did-fail-load', onDidFailLoad);
    contents.on?.('render-process-gone', onRenderProcessGone);

    function startDeadline(phase, ms) {
      clearTimeout(timeoutId);
      timeoutId = setTimeout(() => {
        rejectFailFast(new Error(`Knowledge sheet ${phase} timed out after ${ms}ms.`));
      }, ms);
    }
    startDeadline('load', loadTimeoutMs);

    try {
      await Promise.race([
        Promise.resolve(printWin.loadURL(targetUrl)),
        failFast,
      ]);

      startDeadline('ready', readyTimeoutMs);
      while (!aborted) {
        if (isQuitting()) {
          throw new Error('Desktop app is shutting down.');
        }
        if (printWin.isDestroyed?.() || contents.isDestroyed?.()) {
          throw new Error('Knowledge sheet print window was destroyed.');
        }
        const ready = await Promise.race([
          Promise.resolve(contents.executeJavaScript('window.__LUCERN_SHEET_PRINT_ERROR__ || window.__LUCERN_SHEET_PRINT_READY__ === true')),
          failFast,
        ]);
        if (typeof ready === 'string' && ready.length) throw new Error(ready);
        if (ready === true) break;
        await Promise.race([
          new Promise(resolve => {
            pollTimer = setTimeout(resolve, pollIntervalMs);
          }),
          failFast,
        ]);
      }
    } finally {
      settled = true;
      aborted = true;
      clearTimeout(timeoutId);
      clearTimeout(pollTimer);
      contents.removeListener?.('did-fail-load', onDidFailLoad);
      contents.removeListener?.('render-process-gone', onRenderProcessGone);
    }
  }

  return {
    isBusy: () => pdfExportBusy,
    async exportPdf(event, options) {
      // Gate 1: Origin & Main-Frame Auth
      assertTrustedContent(event);

      // Gate 5: Single-Flight Lock & Quitting Guard
      if (isQuitting()) {
        throw new Error('Desktop app is shutting down.');
      }
      if (pdfExportBusy) {
        throw new Error('Knowledge sheet PDF export is already in progress.');
      }

      pdfExportBusy = true;
      let printWin = null;
      try {
        // Gate 2: Strict Parameter Whitelist & Main-Process URL Construction
        const contentOrigin = getContentOrigin();
        const validated = validateSheetPdfOptions(options, contentOrigin);

        // Gate 3: Sandboxed Offscreen Window
        const width = validated.pageSize === 'A3'
          ? (validated.landscape ? 1680 : 1188)
          : (validated.landscape ? 1280 : 905);
        const height = validated.pageSize === 'A3'
          ? (validated.landscape ? 1188 : 1680)
          : (validated.landscape ? 905 : 1280);

        printWin = makeBrowserWindow({
          show: false,
          width,
          height,
          webPreferences: {
            contextIsolation: true,
            sandbox: true,
            nodeIntegration: false,
            webSecurity: true,
            partition: 'persist:deeptutor',
          },
        });

        const contents = printWin.webContents;
        const allowedPrefix = `${contentOrigin}/`;
        const guardNavigation = (navEvent, navUrl) => {
          if (typeof navUrl !== 'string' || !navUrl.startsWith(allowedPrefix)) {
            navEvent.preventDefault();
          }
        };
        contents.on?.('will-navigate', guardNavigation);
        contents.on?.('will-redirect', guardNavigation);
        contents.setWindowOpenHandler?.(() => ({ action: 'deny' }));

        await waitForPrintReady(printWin, contents, validated.targetUrl);

        if (isQuitting()) {
          throw new Error('Desktop app is shutting down.');
        }

        // Gate 4: True Vector printToPDF & Atomic Save
        const rawPdf = await withDeadline('printToPDF', printTimeoutMs, () => contents.printToPDF({
          printBackground: true,
          preferCSSPageSize: true,
          landscape: validated.landscape,
          pageSize: validated.pageSize,
          margins: { top: 0, bottom: 0, left: 0, right: 0 },
        }));
        const pdfBuffer = Buffer.isBuffer(rawPdf) ? rawPdf : Buffer.from(rawPdf ?? []);
        if (pdfBuffer.length < 5 || pdfBuffer.subarray(0, 5).toString('ascii') !== '%PDF-') {
          throw new Error('Generated PDF output is invalid or empty.');
        }

        printWin.destroy();
        printWin = null;
        if (isQuitting()) {
          throw new Error('Desktop app is shutting down.');
        }

        const win = typeof getWindow === 'function' ? getWindow() : undefined;
        const saveResult = await showSaveDialog(win, {
          defaultPath: `${validated.suggestedFilename}.pdf`,
          filters: [{ name: 'PDF', extensions: ['pdf'] }],
        });
        if (!saveResult || saveResult.canceled || !saveResult.filePath) {
          return { ok: true, canceled: true };
        }

        const targetPath = validateLocalPdfPath(saveResult.filePath);
        const tmpPath = path.join(
          path.dirname(targetPath),
          `.lucern-sheet-${process.pid}-${randomUUID()}.tmp`,
        );
        await withDeadline('write', writeTimeoutMs, async signal => {
          const handle = await fsOps.open(tmpPath, 'wx', 0o600);
          try {
            try {
              signal.throwIfAborted();
              await handle.writeFile(pdfBuffer, { signal });
              signal.throwIfAborted();
              await handle.sync();
            } finally {
              await handle.close();
            }
            signal.throwIfAborted();
            if (isQuitting()) throw new Error('Desktop app is shutting down.');
            await fsOps.rename(tmpPath, targetPath);
          } finally {
            await fsOps.unlink(tmpPath).catch(error => {
              if (error?.code !== 'ENOENT') throw error;
            });
          }
        });

        return { ok: true, canceled: false, filePath: targetPath };
      } finally {
        pdfExportBusy = false;
        if (printWin && !printWin.isDestroyed?.()) {
          try {
            printWin.destroy();
          } catch {}
        }
      }
    },
  };
}
