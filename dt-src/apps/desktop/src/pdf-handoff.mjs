/**
 * Native OS `.pdf` file association handoff for Electron cold-start (`process.argv`),
 * warm `second-instance`, and macOS `open-file`.
 *
 * Security invariants:
 * - Validates every candidate path through `validatePdfHandoffPath` (absolute path,
 *   no `..` traversal, exists as regular file, `.pdf` extension, `%PDF-` header, size bound).
 * - Never injects raw filesystem paths into renderer URLs.
 * - Imports validated PDFs into the local Lucern ReadingStore via `/api/reading/materials`
 *   and opens `/learning/reading/<material_id>`, falling back cleanly to IPC handoff.
 */

import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { validatePdfHandoffPath } from './workspace-file-guard.mjs';

/**
 * Extract the first valid local `.pdf` file path from a string or argv array.
 */
export function extractPdfArgPath(input, options = {}) {
  const validate = options.validatePdfPath ?? validatePdfHandoffPath;
  const candidates = Array.isArray(input) ? input : [input];
  // When given full process.argv, skip argv[0] (executable path)
  const startIndex = Array.isArray(input) && input.length > 1 && !String(input[0] || '').toLowerCase().endsWith('.pdf') ? 1 : 0;

  for (let i = startIndex; i < candidates.length; i += 1) {
    const raw = candidates[i];
    if (typeof raw !== 'string') continue;
    const trimmed = raw.trim().replace(/^"(.*)"$/, '$1').trim();
    if (!trimmed) continue;
    // Skip CLI flags (-flag, --flag, /flag) and protocol URIs
    if (trimmed.startsWith('-') || trimmed.startsWith('/') && !path.isAbsolute(trimmed)) continue;
    if (/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(trimmed)) continue;
    if (path.extname(trimmed).toLowerCase() !== '.pdf') continue;

    const checked = validate(trimmed);
    if (checked?.ok) {
      return checked;
    }
  }
  return null;
}

/**
 * Create a PDF file-association handoff bridge for `main.mjs` and `attached.mjs`.
 */
export function createPdfHandoffBridge({
  validatePdfPath = validatePdfHandoffPath,
  approvePdfFile = () => {},
  getTargetWebContents = () => null,
  getBackendOrigin = () => '',
  getFetchImpl = () => globalThis.fetch,
  focusWindow = () => {},
  navigateMainWindow = () => {},
  readFileImpl = readFile,
  onError = () => {},
} = {}) {
  let pendingPdf = null;
  let importing = false;
  const attachedContents = new WeakSet();

  async function importPdfToReading(pdfInfo) {
    const backendOrigin = getBackendOrigin();
    const fetchImpl = getFetchImpl();
    if (!backendOrigin || typeof fetchImpl !== 'function') {
      return { imported: false, reason: 'backend_not_ready' };
    }
    try {
      const bytes = await readFileImpl(pdfInfo.path);
      const form = new FormData();
      const blob = new Blob([bytes], { type: 'application/pdf' });
      form.append('file', blob, pdfInfo.fileName);

      const endpoint = new URL('/api/reading/materials?reuse=true', backendOrigin).href;
      const response = await fetchImpl(endpoint, {
        method: 'POST',
        credentials: 'include',
        redirect: 'error',
        body: form,
        signal: AbortSignal.timeout(45_000),
      });
      if (!response || !response.ok) {
        return { imported: false, reason: `http_${response?.status ?? 0}` };
      }
      const detail = await response.json();
      const materialId = typeof detail?.material_id === 'string' && detail.material_id.trim()
        ? detail.material_id.trim()
        : '';
      if (!materialId) {
        return { imported: false, reason: 'missing_material_id' };
      }
      return {
        imported: true,
        materialId,
        route: `/learning/reading/${encodeURIComponent(materialId)}`,
      };
    } catch (error) {
      onError(error);
      return { imported: false, reason: 'upload_failed' };
    }
  }

  async function flushToTarget(contents = getTargetWebContents()) {
    if (!pendingPdf || importing) return false;
    if (!contents || contents.isDestroyed?.() || contents.isLoading?.()) return false;

    const current = pendingPdf;
    importing = true;
    try {
      const importRes = await importPdfToReading(current);
      const payload = {
        filePath: current.path,
        fileName: current.fileName,
        sizeBytes: current.sizeBytes,
        imported: importRes.imported,
        materialId: importRes.materialId || null,
        route: importRes.route || '/learning/reading/materials',
      };

      // Update pending payload with import result before notifying renderer
      if (pendingPdf === current) {
        pendingPdf = { ...current, ...payload };
      }

      if (importRes.imported && importRes.route) {
        try { navigateMainWindow(importRes.route); } catch {}
      }

      if (!contents.isDestroyed?.()) {
        try {
          contents.send('desktop:pdf-handoff', payload);
        } catch {}
      }
      return true;
    } finally {
      importing = false;
    }
  }

  function attachWebContents(contents) {
    if (!contents || attachedContents.has(contents) || typeof contents.on !== 'function') return;
    attachedContents.add(contents);
    contents.on('did-finish-load', () => {
      if (pendingPdf) {
        void flushToTarget(contents);
      }
    });
  }

  function capturePdf(input) {
    const info = extractPdfArgPath(input, { validatePdfPath });
    if (!info) return null;

    try { approvePdfFile(info.path); } catch {}
    pendingPdf = {
      path: info.path,
      fileName: info.fileName,
      sizeBytes: info.sizeBytes,
      capturedAt: Date.now(),
    };

    try { focusWindow(); } catch {}

    const target = getTargetWebContents();
    if (target && !target.isDestroyed?.() && !target.isLoading?.()) {
      void flushToTarget(target);
    }
    return pendingPdf;
  }

  function consumePendingPdf() {
    const item = pendingPdf;
    pendingPdf = null;
    return item;
  }

  function peekPendingPdf() {
    return pendingPdf;
  }

  return {
    capturePdf,
    attachWebContents,
    flushToTarget,
    consumePendingPdf,
    peekPendingPdf,
  };
}
