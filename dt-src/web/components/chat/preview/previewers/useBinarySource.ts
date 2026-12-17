"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

// Ceiling for an in-browser office render. docx-preview / exceljs both hold
// the whole document in memory and lay it out synchronously, so a huge file
// would freeze the tab — past this we steer the user to Download instead.
const MAX_BYTES = 25 * 1024 * 1024; // 25 MB

export const SAFE_RASTER_IMAGE_MIME_TYPES: ReadonlySet<string> = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
  "image/avif",
]);

export type BinarySourceOptions = {
  /** Allowlist of safe MIME types when honoring the response Content-Type header. */
  allowedMimeTypes?: ReadonlySet<string>;
};

export type BinarySourceState =
  | { kind: "loading" }
  | { kind: "ready"; buffer: ArrayBuffer; objectUrl?: string }
  | { kind: "error"; message: string };

function resolveBlobMimeType(
  contentTypeHeader: string | null,
  fixedMimeType: string | undefined,
  allowedMimeTypes: ReadonlySet<string> | undefined,
): string | undefined {
  if (fixedMimeType) return fixedMimeType;
  if (!allowedMimeTypes) return undefined;
  const normalized = (contentTypeHeader ?? "").split(";")[0]?.trim().toLowerCase() ?? "";
  if (!normalized || !allowedMimeTypes.has(normalized)) {
    throw new Error(`Unsupported binary MIME type: ${normalized || "missing"}`);
  }
  return normalized;
}

/**
 * Fetch the bytes at *url* as an ArrayBuffer for a client-side office
 * renderer (docx-preview / exceljs) or verified local binary image.
 * Size-guards via the content-length header and aborts on unmount / url change.
 * Mirrors {@link useTextSource} but yields raw bytes instead of decoded text.
 */
export function useBinarySource(
  url: string | null,
  objectMimeType?: string | BinarySourceOptions,
): BinarySourceState {
  const [state, setState] = useState<BinarySourceState>({ kind: "loading" });
  const reqIdRef = useRef(0);
  const fixedMimeType = typeof objectMimeType === "string" ? objectMimeType : undefined;
  const allowedMimeTypes =
    typeof objectMimeType === "object" && objectMimeType !== null
      ? objectMimeType.allowedMimeTypes
      : undefined;

  useEffect(() => {
    if (!url) {
      setState({ kind: "error", message: "Preview source is not available." });
      return;
    }

    const reqId = ++reqIdRef.current;
    const controller = new AbortController();
    let objectUrl: string | undefined;
    setState({ kind: "loading" });

    (async () => {
      try {
        const res = await apiFetch(url, { signal: controller.signal });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blobMimeType = resolveBlobMimeType(
          res.headers.get("content-type"),
          fixedMimeType,
          allowedMimeTypes,
        );
        const lengthHeader = res.headers.get("content-length");
        if (lengthHeader && Number(lengthHeader) > MAX_BYTES) {
          throw new Error(
            "File is too large to preview. Use the Download button.",
          );
        }
        const buffer = await res.arrayBuffer();
        if (controller.signal.aborted || reqIdRef.current !== reqId) return; // superseded
        if (blobMimeType) objectUrl = URL.createObjectURL(new Blob([buffer], { type: blobMimeType }));
        setState({ kind: "ready", buffer, ...(objectUrl ? { objectUrl } : {}) });
      } catch (err) {
        if (controller.signal.aborted) return;
        if (reqIdRef.current !== reqId) return;
        const message =
          err instanceof Error ? err.message : "Failed to load preview";
        setState({ kind: "error", message });
      }
    })();

    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url, fixedMimeType, allowedMimeTypes]);

  return state;
}
