/**
 * Ref-counted shared PDF.js document pool keyed by `materialId`.
 *
 * Dual-viewport split screen (Zotero 7 style) renders two independent views of
 * the SAME PDF. Sharing one loaded `PdfDocument` proxy avoids downloading or
 * buffering a 500+ page PDF twice in the worker and makes split toggling
 * instantaneous (<50ms) while staying well under desktop memory budgets.
 */

import {
  loadPdfjs,
  pdfjsCMapUrl,
  pdfjsWasmUrl,
  type PdfDocument,
} from "./pdfjs-loader";
import { renderMaterialUrl } from "./reading-api";
import { pdfPageCache } from "./pdf-worker-pages";

export interface SharedPdfHandle {
  materialId: string;
  revision: number;
  doc: PdfDocument;
  ratio: number;
  pageLabels: string[] | null;
}

interface PoolEntry {
  poolKey: string;
  materialId: string;
  revision: number;
  refs: number;
  promise: Promise<SharedPdfHandle>;
  task: { destroy: () => Promise<void> } | null;
  destroyed: boolean;
}

const pool = new Map<string, PoolEntry>();

export interface SharedPdfLoadOptions {
  revision?: number;
  wasmUrl?: string;
  cMapUrl?: string;
  cMapPacked?: boolean;
  disableAutoFetch?: boolean;
  disableStream?: boolean;
  rangeChunkSize?: number;
  canvasMaxAreaInBytes?: number;
}

async function openFreshDocument(
  materialId: string,
  revision: number,
  entry: PoolEntry,
  options?: SharedPdfLoadOptions,
): Promise<SharedPdfHandle> {
  const pdfjs = await loadPdfjs();
  if (entry.destroyed) {
    throw new Error("PDF load cancelled");
  }
  const loadingTask = pdfjs.getDocument({
    url: renderMaterialUrl(materialId),
    wasmUrl: options?.wasmUrl ?? pdfjsWasmUrl(),
    cMapUrl: options?.cMapUrl ?? pdfjsCMapUrl(),
    cMapPacked: options?.cMapPacked ?? true,
    withCredentials: true,
    disableAutoFetch: options?.disableAutoFetch ?? true,
    disableStream: options?.disableStream ?? true,
    rangeChunkSize: options?.rangeChunkSize ?? 1 << 20,
    canvasMaxAreaInBytes: options?.canvasMaxAreaInBytes ?? 64 * 1024 * 1024,
  });
  entry.task = loadingTask;
  if (entry.destroyed) {
    void loadingTask.destroy();
    throw new Error("PDF load cancelled");
  }
  const opened: PdfDocument = await loadingTask.promise;
  if (entry.destroyed) {
    void loadingTask.destroy();
    throw new Error("PDF load cancelled");
  }
  const first = await pdfPageCache(opened).get(1);
  const viewport = first.getViewport({ scale: 1 });
  let pageLabels: string[] | null = null;
  try {
    if (typeof opened.getPageLabels === "function") {
      const rawLabels = await opened.getPageLabels();
      if (Array.isArray(rawLabels) && rawLabels.some((lbl) => typeof lbl === "string" && lbl.trim())) {
        pageLabels = rawLabels.map((lbl) => (typeof lbl === "string" ? lbl.trim() : ""));
      }
    }
  } catch {
    pageLabels = null;
  }
  if (entry.destroyed) {
    void loadingTask.destroy();
    throw new Error("PDF load cancelled");
  }
  return {
    materialId,
    revision,
    doc: opened,
    ratio: viewport.width > 0 ? viewport.height / viewport.width : 1.414,
    pageLabels,
  };
}

export function acquireSharedPdfDocument(
  materialId: string,
  options?: SharedPdfLoadOptions,
): {
  promise: Promise<SharedPdfHandle>;
  release: () => void;
} {
  const revision = Number.isFinite(options?.revision) ? Number(options?.revision) : 0;
  const poolKey = `${materialId}:${revision}`;
  let entry = pool.get(poolKey);
  if (!entry || entry.destroyed) {
    const created: PoolEntry = {
      poolKey,
      materialId,
      revision,
      refs: 0,
      task: null,
      destroyed: false,
      promise: Promise.resolve() as unknown as Promise<SharedPdfHandle>,
    };
    created.promise = openFreshDocument(materialId, revision, created, options).catch((err) => {
      if (pool.get(poolKey) === created) {
        pool.delete(poolKey);
      }
      throw err;
    });
    // Prevent unhandled rejection noise when all callers release before load settles.
    void created.promise.catch(() => {});
    pool.set(poolKey, created);
    entry = created;
  }
  entry.refs += 1;
  const activeEntry = entry;
  let released = false;

  return {
    promise: activeEntry.promise,
    release: () => {
      if (released) return;
      released = true;
      activeEntry.refs = Math.max(0, activeEntry.refs - 1);
      if (activeEntry.refs === 0) {
        activeEntry.destroyed = true;
        if (pool.get(poolKey) === activeEntry) {
          pool.delete(poolKey);
        }
        void activeEntry.task?.destroy();
      }
    },
  };
}

/** Test-only helper to clear any leaked handles between isolated test runs. */
export function resetSharedPdfDocumentPool(): void {
  for (const entry of pool.values()) {
    entry.destroyed = true;
    void entry.task?.destroy();
  }
  pool.clear();
}
