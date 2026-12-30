/**
 * Native OS `.pdf` file association handoff for Electron cold-start (`process.argv`),
 * warm `second-instance`, and macOS `open-file`.
 *
 * Security invariants:
 * - Validates every candidate path through `validatePdfHandoffPath` (absolute path,
 *   no `..` traversal, exists as regular file, `.pdf` extension, `%PDF-` header, size bound).
 * - Never injects raw filesystem paths into renderer URLs.
 * - Imports validated PDFs into the local Lucern ReadingStore via `/api/reading/materials`,
 *   reuses or creates a Reading Workspace via `/api/reading/workspaces`, and opens
 *   `/learning/reading/<workspace_id>?material=<material_id>`, falling back cleanly
 *   to `/learning/reading/materials` + IPC handoff without ever looping.
 */

import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { discardResponse } from './response-cleanup.mjs';
import { validatePdfHandoffPath } from './workspace-file-guard.mjs';

function findMatchingWorkspaceId(workspacesPayload, materialId) {
  const list = Array.isArray(workspacesPayload?.workspaces) ? workspacesPayload.workspaces : [];
  let fallbackMatch = '';
  for (const ws of list) {
    const wsId = typeof ws?.workspace_id === 'string' ? ws.workspace_id.trim() : '';
    if (!wsId) continue;
    const tabs = Array.isArray(ws?.tabs) ? ws.tabs : [];
    const tabIds = tabs
      .map(tab => String(tab?.material?.material_id ?? tab?.material_id ?? '').trim())
      .filter(Boolean);
    if (tabIds.length === 1 && tabIds[0] === materialId) {
      return wsId;
    }
    if (!fallbackMatch && (tabIds.includes(materialId) || ws?.active_material_id === materialId)) {
      fallbackMatch = wsId;
    }
  }
  return fallbackMatch;
}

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
    if (trimmed.startsWith('-') || (trimmed.startsWith('/') && !path.isAbsolute(trimmed))) continue;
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
  handoffDeliveryTimeoutMs = 1200,
  onError = () => {},
} = {}) {
  /** Unflushed PDF awaiting upload & navigation (cleared once flushed so did-finish-load never loops). */
  let queuedPdf = null;
  /** Latest flushed handoff payload retrievable by renderer via consumePendingPdf(). */
  let pendingConsumer = null;
  let importing;
  let handoffGeneration = 0;
  let cancelPendingDelivery = null;
  let attachedContents;
  let disposed = false;

  function clearPendingDelivery() {
    if (typeof cancelPendingDelivery === 'function') {
      const cancel = cancelPendingDelivery;
      cancelPendingDelivery = null;
      try { cancel(); } catch {}
    }
  }

  async function resolveReadingWorkspaceId(backendOrigin, fetchImpl, materialId, title, signal) {
    try {
      const listUrl = new URL('/api/reading/workspaces?navigation=true', backendOrigin).href;
      const listResp = await fetchImpl(listUrl, {
        method: 'GET',
        credentials: 'include',
        redirect: 'error',
        signal: AbortSignal.timeout(10_000),
      });
      if (listResp?.ok && !signal.aborted) {
        const existingId = findMatchingWorkspaceId(await listResp.json(), materialId);
        if (existingId) return existingId;
      } else {
        void discardResponse(listResp);
      }
    } catch {
      // Fall through to workspace creation.
    }

    if (signal.aborted) return '';
    try {
      const createUrl = new URL('/api/reading/workspaces', backendOrigin).href;
      const createResp = await fetchImpl(createUrl, {
        method: 'POST',
        credentials: 'include',
        redirect: 'error',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: String(title || 'PDF').slice(0, 300),
          material_ids: [materialId],
        }),
        signal: AbortSignal.timeout(15_000),
      });
      if (createResp?.ok && !signal.aborted) {
        const created = await createResp.json();
        const wsId = typeof created?.workspace?.workspace_id === 'string'
          ? created.workspace.workspace_id.trim()
          : (typeof created?.workspace_id === 'string' ? created.workspace_id.trim() : '');
        if (wsId) return wsId;
      } else {
        void discardResponse(createResp);
      }
    } catch (error) {
      if (!signal.aborted) onError(error);
    }
    return '';
  }

  async function importPdfToReading(pdfInfo, signal) {
    const backendOrigin = getBackendOrigin();
    const transport = getFetchImpl();
    if (!backendOrigin || typeof transport !== 'function') {
      return { imported: false, retryable: true, reason: 'backend_not_ready' };
    }
    const fetchImpl = (url, options) => transport(url, {
      ...options, signal: AbortSignal.any([signal, options.signal]),
    });
    try {
      const bytes = await readFileImpl(pdfInfo.path, { signal });
      signal.throwIfAborted();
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
      if (!response || !response.ok || signal.aborted) {
        void discardResponse(response);
        return { imported: false, retryable: false, reason: `http_${response?.status ?? 0}` };
      }
      const detail = await response.json();
      signal.throwIfAborted();
      const materialId = typeof detail?.material_id === 'string' && detail.material_id.trim()
        ? detail.material_id.trim()
        : '';
      if (!materialId) {
        return { imported: false, retryable: false, reason: 'missing_material_id' };
      }
      const title =
        (typeof detail?.title === 'string' && detail.title.trim()) ||
        pdfInfo.fileName.replace(/\.pdf$/i, '') ||
        pdfInfo.fileName;
      const workspaceId = await resolveReadingWorkspaceId(backendOrigin, fetchImpl, materialId, title, signal);
      const route = workspaceId
        ? `/learning/reading/${encodeURIComponent(workspaceId)}?material=${encodeURIComponent(materialId)}`
        : '/learning/reading/materials';
      return {
        imported: true,
        retryable: false,
        materialId,
        workspaceId: workspaceId || null,
        route,
      };
    } catch (error) {
      if (!signal.aborted) onError(error);
      return { imported: false, retryable: false, reason: 'upload_failed' };
    }
  }

  async function flushToTarget(contents = getTargetWebContents()) {
    if (!queuedPdf || importing) return false;
    if (!contents || contents.isDestroyed?.() || contents.isLoading?.()) return false;

    const current = queuedPdf;
    // Dequeue BEFORE awaiting async upload/navigation so did-finish-load on the navigated page
    // can never re-upload the same PDF in an infinite loop.
    queuedPdf = null;
    importing = new AbortController();
    try {
      const importRes = await importPdfToReading(current, importing.signal);
      // If a newer PDF superseded this one while uploading, discard stale result without navigating or sending.
      if (current.generation !== handoffGeneration) {
        return false;
      }
      if (importRes.retryable) {
        // Backend wasn't ready yet; keep queued unless a newer PDF superseded it.
        if (!queuedPdf) queuedPdf = current;
        return false;
      }

      const payload = {
        filePath: current.path,
        fileName: current.fileName,
        sizeBytes: current.sizeBytes,
        imported: importRes.imported,
        materialId: importRes.materialId || null,
        workspaceId: importRes.workspaceId || null,
        route: importRes.route || '/learning/reading/materials',
      };

      pendingConsumer = payload;

      const deliverHandoff = () => {
        if (current.generation !== handoffGeneration) return;
        const latest = getTargetWebContents();
        const target = latest && !latest.isDestroyed?.() && typeof latest.send === 'function'
          ? latest
          : contents;
        if (target && !target.isDestroyed?.() && typeof target.send === 'function') {
          try {
            target.send('desktop:pdf-handoff', payload);
          } catch {}
        }
      };

      const shouldNavigate = Boolean(importRes.imported && importRes.route);
      let alreadyOnRoute = false;
      if (shouldNavigate) {
        try {
          const curUrl = contents.getURL?.() || '';
          if (curUrl) {
            const parsed = new URL(curUrl);
            alreadyOnRoute = `${parsed.pathname}${parsed.search}${parsed.hash}` === importRes.route;
          }
        } catch {}
      }

      clearPendingDelivery();
      const waitForNavigation = shouldNavigate && !alreadyOnRoute && typeof contents.once === 'function';
      if (waitForNavigation) {
        let delivered = false;
        let fallbackTimer = null;
        const cleanup = () => {
          if (fallbackTimer) {
            clearTimeout(fallbackTimer);
            fallbackTimer = null;
          }
          contents.removeListener?.('did-finish-load', sendOnce);
          if (cancelPendingDelivery === cancelDelivery) {
            cancelPendingDelivery = null;
          }
        };
        const cancelDelivery = () => {
          delivered = true;
          cleanup();
        };
        const sendOnce = () => {
          if (delivered) return;
          delivered = true;
          cleanup();
          deliverHandoff();
        };
        cancelPendingDelivery = cancelDelivery;
        contents.once('did-finish-load', sendOnce);
        let navigatedOk = false;
        try {
          navigatedOk = navigateMainWindow(importRes.route) !== false;
        } catch {
          navigatedOk = false;
        }
        if (!navigatedOk) {
          sendOnce();
        } else if (!delivered) {
          fallbackTimer = setTimeout(sendOnce, handoffDeliveryTimeoutMs);
          fallbackTimer.unref?.();
        }
      } else {
        if (shouldNavigate) {
          try { navigateMainWindow(importRes.route); } catch {}
        }
        deliverHandoff();
      }
      return true;
    } finally {
      importing = undefined;
      // A retryable import requeues the same PDF. Wait for backend readiness
      // instead of starving that event with an endless chain of microtasks.
      if (queuedPdf && queuedPdf !== current) {
        const nextTarget = getTargetWebContents();
        if (nextTarget && !nextTarget.isDestroyed?.() && !nextTarget.isLoading?.()) {
          void flushToTarget(nextTarget);
        }
      }
    }
  }

  function onLoad() {
    if (queuedPdf) void flushToTarget(attachedContents?.deref());
  }

  function attachWebContents(contents) {
    if (disposed || !contents || typeof contents.on !== 'function') return;
    const previous = attachedContents?.deref();
    if (previous === contents) return;
    previous?.removeListener?.('did-finish-load', onLoad);
    attachedContents = new WeakRef(contents);
    contents.on('did-finish-load', onLoad);
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    handoffGeneration++;
    queuedPdf = pendingConsumer = null;
    importing?.abort();
    clearPendingDelivery();
    attachedContents?.deref()?.removeListener?.('did-finish-load', onLoad);
    attachedContents = undefined;
  }

  function capturePdf(input) {
    if (disposed) return null;
    const info = extractPdfArgPath(input, { validatePdfPath });
    if (!info) return null;

    try { approvePdfFile(info.path); } catch {}
    handoffGeneration += 1;
    importing?.abort();
    clearPendingDelivery();
    const entry = {
      path: info.path,
      fileName: info.fileName,
      sizeBytes: info.sizeBytes,
      capturedAt: Date.now(),
      generation: handoffGeneration,
    };
    queuedPdf = entry;
    pendingConsumer = null;

    try { focusWindow(); } catch {}

    const target = getTargetWebContents();
    if (target && !target.isDestroyed?.() && !target.isLoading?.()) {
      void flushToTarget(target);
    }
    return entry;
  }

  function consumePendingPdf() {
    const item = pendingConsumer;
    pendingConsumer = null;
    return item;
  }

  function peekPendingPdf() {
    return queuedPdf ?? pendingConsumer;
  }

  return {
    capturePdf,
    attachWebContents,
    dispose,
    flushToTarget,
    consumePendingPdf,
    peekPendingPdf,
  };
}
